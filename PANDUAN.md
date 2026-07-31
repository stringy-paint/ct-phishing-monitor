# Panduan Penguasaan Kode

Dokumen ini ditulis untukmu — peneliti yang akan mempertanggungjawabkan kode
ini di depan penguji. Bukan untuk pengembang lain yang akan melanjutkan
proyeknya.

Asumsinya: kamu paham pemrograman, tetapi tidak ingat detail keputusan yang
diambil saat implementasi. Setiap bagian ditulis supaya kamu bisa menjawab
pertanyaan, bukan sekadar tahu bahwa kodenya ada.

**Cara memakai dokumen ini menjelang sidang:**

1. Baca Bagian 2 sampai kamu bisa menceritakan perjalanan satu domain tanpa
   melihat catatan. Ini pertahanan terkuatmu — penguji jauh lebih percaya
   pada orang yang bisa menelusuri satu kasus nyata daripada yang menghafal
   arsitektur.
2. Hafalkan tabel kategori di Bagian 1. Pertanyaan "mana yang kamu buat
   sendiri" hampir pasti muncul.
3. Baca Bagian 5 dua kali. Bagian yang berisi keterbatasan adalah yang paling
   penting — mengakui batasan sejak awal jauh lebih aman daripada terpojok.

---

# Daftar Isi

- [Bagian 1 — Peta kode](#bagian-1--peta-kode)
- [Bagian 2 — Alur ujung ke ujung](#bagian-2--alur-ujung-ke-ujung)
- [Bagian 3 — Daftar perintah lengkap](#bagian-3--daftar-perintah-lengkap)
- [Bagian 4 — Keputusan teknis dan alasannya](#bagian-4--keputusan-teknis-dan-alasannya)
- [Bagian 5 — Pertanyaan penguji](#bagian-5--pertanyaan-penguji)
- [Bagian 6 — Ketika ada yang rusak](#bagian-6--ketika-ada-yang-rusak)
- [Bagian 7 — Istilah teknis](#bagian-7--istilah-teknis)

---

# Bagian 1 — Peta kode

## Arti tiga kategori

| Kategori | Arti | Kalau penguji bertanya |
|---|---|---|
| **[INTI]** | Kontribusi penelitian. Keputusan desainnya milikmu, dan hasilnya memengaruhi temuan skripsi. | "Ini yang saya rancang dan ukur sendiri." |
| **[PENDUKUNG]** | Diperlukan supaya sistem jalan, tetapi bukan kebaruan. Rekayasa yang benar, bukan penelitian. | "Ini perlu agar sistemnya bekerja; pendekatannya standar." |
| **[RUTIN]** | Konfigurasi, utilitas, perancah. | "Ini pekerjaan rumah tangga kode." |

Total kode di `src/`: **±4.700 baris**. Yang benar-benar [INTI] sekitar
**1.900 baris** — kurang dari separuh. Angka ini penting: kalau penguji
menyangka semuanya kontribusi, kamu justru terlihat melebih-lebihkan. Kalau
kamu sendiri yang memisahkan mana perancah dan mana penelitian, kamu terlihat
menguasai.

## Ringkasan per kategori

| Kategori | Berkas | Baris |
|---|---|---|
| [INTI] | 14 | ±1.900 |
| [PENDUKUNG] | 17 | ±2.100 |
| [RUTIN] | 7 | ±700 |

## Daftar berkas

### Akar `src/`

| Berkas | Baris | Kategori | Tugasnya |
|---|---|---|---|
| `config.py` | 74 | **[RUTIN]** | Menampung seluruh pengaturan sistem dari berkas `.env`, sehingga tidak ada alamat, kunci, atau ambang yang ditulis tetap di kode. |
| `db.py` | 357 | **[PENDUKUNG]** | Mendefinisikan sembilan tabel basis data (skema bagian 8 spesifikasi) dan menyediakan operasi tulis-baca yang dipakai pipa data. |
| `ethics.py` | 318 | **[INTI]** | Menegakkan batas etika bagian 11 **di lapisan transport HTTP**: menolak metode selain GET, menolak GET yang membawa badan, menolak tujuan jaringan privat, dan membatasi laju permintaan secara adaptif. |
| `export.py` | 385 | **[INTI]** | Menghitung dan mengekspor tujuh berkas CSV keluaran bagian 10 — inilah instrumen pengukuran penelitianmu (presisi, recall, F1, keunggulan waktu, matriks kesepakatan). |
| `migrate.py` | 138 | **[RUTIN]** | Mengubah skema basis data tanpa merusak data yang sudah terkumpul, dengan cadangan otomatis. |

### `src/ingest/` — pengambilan data Certificate Transparency

| Berkas | Baris | Kategori | Tugasnya |
|---|---|---|---|
| `checkpoint.py` | 44 | **[INTI]** | Membaca berkas `checkpoint` sebuah log CT untuk mengetahui ada berapa entri di dalamnya saat ini. |
| `tiles.py` | 63 | **[INTI]** | Menyusun alamat URL ubin data menurut aturan pengalamatan C2SP dan mengunduhnya, termasuk menangani ubin yang belum penuh. |
| `entries.py` | 96 | **[INTI]** | Mengurai byte mentah ubin menjadi entri sertifikat satu per satu (struktur biner `TileLeaf`). |
| `certs.py` | 69 | **[PENDUKUNG]** | Mengambil nama domain dari sertifikat X.509 (kolom CN dan ekstensi SAN) memakai pustaka `cryptography`. |
| `loglist.py` | 64 | **[PENDUKUNG]** | Mengambil daftar log CT resmi secara dinamis dan menyaring hanya log arsitektur baru yang berstatus dapat dipakai. |
| `run.py` | 340 | **[PENDUKUNG]** | Loop utama yang menjalankan semua di atas terus-menerus, menyimpan posisi baca, dan mundur teratur ketika log menolak. |
| `stats.py` | 37 | **[RUTIN]** | Menampilkan ringkasan isi basis data ke layar. |

> **Kenapa `checkpoint.py`, `tiles.py`, dan `entries.py` [INTI]?** Kontribusi
> pertama skripsimu adalah "pemantau dibangun di atas arsitektur CT terkini
> (static-ct-api), bukan RFC 6962 yang sudah dipensiunkan". Ekosistem Python
> untuk arsitektur baru ini masih sangat tipis, sehingga ketiga berkas ini
> adalah implementasi sendiri dari spesifikasi C2SP — bukan pemanggilan
> pustaka. Total hanya 203 baris, tetapi 203 baris inilah yang membuat klaim
> "arsitektur terkini" bisa dipertahankan.

### `src/filter/` — penyaringan kandidat

| Berkas | Baris | Kategori | Tugasnya |
|---|---|---|---|
| `candidates.py` | 259 | **[INTI]** | Memutuskan apakah sebuah nama domain layak dicurigai menyaru institusi Indonesia, lewat tiga jalur: token merek, jarak edit, dan varian karakter mirip. |
| `random_labels.py` | 73 | **[INTI]** | Menolak kecocokan token yang sebenarnya kebetulan muncul di dalam pengenal acak buatan mesin (UUID, heksadesimal, string acak). |
| `refilter.py` | 82 | **[PENDUKUNG]** | Menerapkan ulang penyaring pada domain yang sudah tersimpan, untuk mengukur berapa yang tersaring keluar setelah penyaring diperketat. |

> **Kenapa keduanya [INTI]?** Kontribusi kedua skripsimu adalah "konteks
> institusi Indonesia — daftar target dan pola penyaruan lokal". Aturan
> pencocokan di `candidates.py` (batas non-huruf, varian confusable untuk
> singkatan tiga huruf, penanganan punycode) dan aturan penolakan di
> `random_labels.py` adalah pola yang kamu rancang dan **ukur**: penerapannya
> mencoret 630 dari 3.248 kandidat sebagai positif palsu. Angka itu masuk
> Bab V.

### `src/scorers/` — tiga penilai risiko

| Berkas | Baris | Kategori | Tugasnya |
|---|---|---|---|
| `rule.py` | 249 | **[INTI]** | **Penilai A**: menghitung skor dari delapan sinyal berbobot dan menyimpan daftar sinyal mana saja yang menyala beserta buktinya. |
| `embedding.py` | 151 | **[INTI]** | **Penilai B**: mengubah nama domain menjadi vektor makna, membandingkannya dengan daftar target, lalu menormalkan kemiripannya ke skala 0-100 dengan kalibrasi per model. |
| `tokenize.py` | 82 | **[INTI]** | Memecah nama domain menjadi frasa terbaca manusia (`masuk-brimo2024.online` → `masuk brimo`) supaya model embedding punya sesuatu yang bermakna untuk dibaca. |
| `llm_scorer.py` | 73 | **[INTI]** | **Penilai C**: menyusun kelompok domain, merakit prompt berversi, dan mengatur alur cache → panggil model → validasi. |
| `calibrate_embedding.py` | 85 | **[INTI]** | Mengukur rentang kerja kemiripan sebuah model embedding, menghasilkan konstanta kalibrasi yang dipakai `embedding.py`. |
| `compare_embedding.py` | 135 | **[INTI]** | Membandingkan dua model embedding pada kandidat yang sama — perbandingan yang diwajibkan spesifikasi bagian 7. |
| `embedding_backend.py` | 73 | **[PENDUKUNG]** | Memilih mesin inferensi embedding secara otomatis (`sentence-transformers`, atau `fastembed` bila yang pertama tidak dapat dimuat). |
| `run_rule.py` | 87 | **[PENDUKUNG]** | Menjalankan Penilai A atas seluruh kandidat dan menyimpan hasilnya. |
| `run_embedding.py` | 77 | **[PENDUKUNG]** | Menjalankan Penilai B atas seluruh kandidat dan menyimpan hasilnya. |
| `run_llm.py` | 150 | **[PENDUKUNG]** | Menjalankan Penilai C atas seluruh kandidat dan menyimpan hasilnya. |
| `report.py` | 89 | **[RUTIN]** | Menampilkan dan mengekspor daftar kandidat terurut skor ke layar atau CSV. |

### `src/llm/` — lapisan penyedia model bahasa

| Berkas | Baris | Kategori | Tugasnya |
|---|---|---|---|
| `prompts/v1.txt` | — | **[INTI]** | Isi prompt Penilai C: mendefinisikan arti tiap rentang skor dan menegaskan bahwa domain resmi bernilai 0. |
| `prompts/__init__.py` | 23 | **[INTI]** | Memuat prompt menurut versinya dan mencatat riwayat perubahan versi. |
| `context.py` | 49 | **[INTI]** | Memilih target mana yang disertakan sebagai konteks di prompt — target yang cocok plus tiga pembanding sekategori, bukan seluruh daftar. |
| `cache.py` | 98 | **[INTI]** | Menyimpan hasil penilaian dengan kunci gabungan `(penyedia, model, versi prompt, domain)`, sehingga mengganti model atau prompt otomatis membatalkan cache lama. |
| `base.py` | 46 | **[PENDUKUNG]** | Mendefinisikan satu-satunya antarmuka yang dikenal sistem di luar lapisan adaptor. |
| `schema.py` | 100 | **[PENDUKUNG]** | Membersihkan dan memvalidasi JSON yang dikeluarkan model (membuang blok `<think>`, pagar kode, kalimat pengantar). |
| `adapters/__init__.py` | 35 | **[PENDUKUNG]** | Pabrik yang memilih adaptor penyedia berdasarkan berkas `.env`. |
| `adapters/openai_compatible.py` | 189 | **[PENDUKUNG]** | Adaptor untuk semua penyedia berantarmuka kompatibel OpenAI: Ollama lokal, server kampus, Groq, dan lainnya. |
| `health.py` | 34 | **[RUTIN]** | Memeriksa apakah penyedia model dapat dihubungi. |
| `rescore.py` | 23 | **[RUTIN]** | Perintah penilaian ulang dengan penyedia atau model lain (diwajibkan spesifikasi bagian 4.5). |

> **Kenapa `cache.py` [INTI] tetapi `adapters/` hanya [PENDUKUNG]?** Adaptor
> adalah rekayasa biasa — memanggil HTTP dan mengurai JSON. Yang menentukan
> **kesahihan penelitian** adalah kunci cache-nya. Kalau cache hanya berkunci
> nama domain, mengganti model diam-diam akan memakai hasil model lama, dan
> seluruh perbandingan antar-model di Bab V menjadi tidak sah. Kunci gabungan
> itulah yang membuat perbandingan bisa dipertanggungjawabkan.

### `src/verify/` — verifikasi pasif

| Berkas | Baris | Kategori | Tugasnya |
|---|---|---|---|
| `passive.py` | 238 | **[PENDUKUNG]** | Melakukan resolusi DNS, permintaan HTTP GET, dan tangkapan layar lewat peramban terkendali, dengan penjaga etika di lapisan peramban. |
| `run.py` | 159 | **[PENDUKUNG]** | Memilih kandidat mana yang diverifikasi lebih dulu (skor Penilai A tertinggi) dan menjalankannya secara paralel terbatas. |

### `src/blacklist/` — pemantau daftar hitam

| Berkas | Baris | Kategori | Tugasnya |
|---|---|---|---|
| `sources.py` | 212 | **[INTI]** | Mengambil empat sumber daftar hitam, termasuk implementasi pencarian berbasis awalan hash Google Safe Browsing v5. |
| `run.py` | 157 | **[INTI]** | Mencocokkan kandidat dengan daftar hitam dan **menghitung keunggulan waktu** — selisih jam antara kemunculan di CT dan kemunculan di daftar hitam. |

> **Kenapa [INTI]?** Kontribusi keempat skripsimu adalah "pengukuran
> keunggulan waktu deteksi terhadap daftar hitam publik". Dua berkas ini
> adalah alat ukurnya. Tanpa keduanya, klaim "lebih cepat daripada daftar
> hitam" hanya asumsi.

### `src/api/` dan `src/dashboard/` — antarmuka

| Berkas | Baris | Kategori | Tugasnya |
|---|---|---|---|
| `api/app.py` | 161 | **[PENDUKUNG]** | Server web yang menyajikan daftar kandidat, halaman detail, antarmuka pelabelan manual, dan pemicu ekspor. |
| `api/queries.py` | 241 | **[PENDUKUNG]** | Kueri basis data bersama yang dipakai dasbor dan ekspor, supaya angka di layar dan di CSV selalu sama definisinya. |
| `dashboard/templates/*.html` | 7 berkas | **[PENDUKUNG]** | Templat HTML halaman dasbor dan pelabelan. |

> Antarmuka pelabelan manual sebenarnya berbatasan dengan [INTI] karena
> menghasilkan kebenaran acuan penelitian. Tetapi yang bernilai penelitian
> adalah **labelnya**, bukan kode formulirnya. Kalau ditanya, katakan: "kode
> antarmukanya standar; yang jadi kontribusi adalah label yang saya hasilkan
> dengannya."

### Berkas data

| Berkas | Kategori | Tugasnya |
|---|---|---|
| `data/targets.yaml` | **[INTI]** | Daftar 55 institusi Indonesia beserta domain sah, alias, dan kategorinya. Spesifikasi menyebutnya "artefak kontribusi penelitian" secara eksplisit. |

---

# Bagian 2 — Alur ujung ke ujung

Kita telusuri satu domain nyata dari basis datamu:

```
aktivasi-ulang-bima-mobile.web-pusat-id.biz.id
```

Ini phishing sungguhan yang menyaru layanan **Bima** (aplikasi pelanggan
Indosat Ooredoo Hutchison). Nama domainnya berbunyi seperti "aktivasi ulang
Bima Mobile" — persis narasi yang dipakai penipu untuk memancing korban
memasukkan nomor dan kode OTP.

Kalau penguji hanya punya waktu untuk satu pertanyaan, kemungkinan besar
pertanyaannya adalah "coba jelaskan bagaimana sistemmu bekerja". Ceritakan
domain ini.

## Tahap 0 — Sertifikat diterbitkan

Sebelum sistem kita terlibat, ada yang mendaftarkan domain lalu meminta
sertifikat HTTPS gratis. Dari basis data:

```
issuer      = CN=YR2, O=Let's Encrypt, C=US
not_before  = 2026-07-04 08:20:30
not_after   = 2026-10-02 08:20:29
```

Sertifikat terbit 4 Juli 2026, berlaku 90 hari. **Inilah dasar seluruh
penelitianmu**: penyerang tidak bisa menghindari langkah ini. Peramban modern
menolak sertifikat yang tidak tercatat di log Certificate Transparency, jadi
setiap sertifikat HTTPS wajib diumumkan ke log publik sebelum berguna.

## Tahap 1 — Sertifikat diambil dari log CT

**Berkas yang bekerja:** `src/ingest/loglist.py` → `checkpoint.py` →
`tiles.py` → `entries.py`

### 1a. Memilih log mana yang dipantau

`fetch_usable_tiled_logs()` mengunduh daftar log resmi yang dipakai peramban
(`log_list.json` dari Google), lalu menyaring dua hal: hanya log arsitektur
baru (`tiled_logs`), dan hanya yang berstatus `usable`. Alamat log **tidak
pernah ditulis tetap di kode** — kalau operator menutup satu log dan membuka
yang lain, sistem ikut menyesuaikan sendiri.

Sertifikat kita ditemukan di:

```
log_id      = JuNkblhpISO8ND9HJDWbN5LNJFqI2BXTkzP9mRirRyM=
description = IPng Networks 'Halloumi2026h2a'
```

### 1b. Menanyakan ada berapa entri sekarang

`parse_checkpoint()` membaca berkas `checkpoint` milik log itu. Isinya
sederhana:

```
<nama log>
<jumlah entri, angka desimal>
<hash akar pohon, base64>
<baris kosong>
— <tanda tangan>
```

Yang kita pakai hanya baris kedua: ukuran pohon. Saat entri kita diambil,
log itu sudah berisi ratusan juta entri.

### 1c. Menghitung ubin mana yang harus diunduh

Entri kita ada di posisi:

```
entry_index = 767.149.711
```

Satu **ubin** berisi tepat 256 entri. Jadi:

```
767.149.711 ÷ 256 = 2.996.678 sisa 143
```

Artinya entri kita adalah entri ke-143 di dalam ubin nomor 2.996.678.

`encode_tile_index()` mengubah nomor ubin menjadi potongan alamat menurut
aturan C2SP: tiga digit per potongan, semua kecuali yang terakhir diberi
awalan `x`:

```
2996678  →  x002/x996/678
```

Sehingga alamat lengkapnya:

```
https://halloumi2026h2a.mon.ct.ipng.ch/tile/data/x002/x996/678
```

Kenapa dipecah begini? Supaya operator log bisa menyimpan jutaan ubin sebagai
berkas biasa di direktori bertingkat, tanpa satu direktori berisi jutaan
berkas. Ini alasan arsitektur baru jauh lebih murah dioperasikan daripada
RFC 6962 — dan alasan kenapa yang kita lakukan hanyalah mengunduh berkas
statis, bukan memanggil API.

### 1d. Mengurai byte mentah menjadi sertifikat

`parse_entry_bundle()` di `entries.py` membaca byte ubin. Setiap entri
berbentuk struktur biner `TileLeaf`. Inilah bagian tersulit di seluruh Tahap
1, jadi mari kita baca kodenya baris per baris:

```python
while not r.eof:
    timestamp_ms = r.uint(8)          # (1)
    entry_type = r.uint(2)            # (2)

    if entry_type == X509_ENTRY:
        leaf_der = r.opaque(3)        # (3)
    elif entry_type == PRECERT_ENTRY:
        r.take(_FINGERPRINT_LEN)      # (4)
        r.opaque(3)                   # (5)

    r.opaque(2)                       # (6)

    if entry_type == PRECERT_ENTRY:
        cert_der = r.opaque(3)        # (7)
    else:
        cert_der = leaf_der
```

1. **`r.uint(8)`** — baca 8 byte sebagai bilangan bulat: waktu log menerima
   entri, dalam milidetik. Semua bilangan disimpan *big-endian* (byte paling
   berarti dulu).
2. **`r.uint(2)`** — baca 2 byte: jenis entri. `0` berarti sertifikat biasa,
   `1` berarti *precertificate* (sertifikat pra-terbit).
3. **`r.opaque(3)`** — baca 3 byte sebagai panjang, lalu baca sebanyak itu.
   Hasilnya sertifikat DER utuh. Kenapa panjangnya 3 byte? Karena sertifikat
   bisa mencapai 16 MB, dan 2 byte hanya cukup untuk 65 KB.
4. Untuk precert, ada 32 byte `issuer_key_hash` yang kita lewati — tidak
   dipakai monitor.
5. Lalu ada `TBSCertificate` yang **juga kita lewati**. Ini penting dan mudah
   salah: TBS bukan sertifikat lengkap, jadi tidak bisa dimuat pustaka X.509.
6. Ekstensi, dilewati.
7. **Barulah di sini** sertifikat pra-terbit yang utuh muncul, dan inilah
   yang kita urai.

Kalau penguji bertanya "apa bagian tersulit dari implementasimu", jawabannya
poin 5 dan 7: perbedaan antara TBSCertificate dan pre_certificate. Salah di
situ membuat separuh entri gagal diurai. Sistemmu memproses lebih dari 100
ribu entri live dengan **nol kegagalan urai**.

### 1e. Mengambil nama domain

`parse_certificate()` di `certs.py` memuat DER lalu mengambil dua tempat:

- **CN (Common Name)** di bagian subject — cara lama, satu nama saja.
- **SAN (Subject Alternative Name)** — ekstensi standar, bisa berisi puluhan
  nama sekaligus.

Dari sertifikat kita keluarlah nama `aktivasi-ulang-bima-mobile.web-pusat-id.biz.id`.

Nama dinormalkan: huruf kecil, titik di ujung dibuang, dan awalan `*.` pada
wildcard dihapus (jadi `*.contoh.com` disimpan sebagai `contoh.com`).

## Tahap 2 — Domain lolos penyaring

**Berkas yang bekerja:** `src/filter/candidates.py` dan `random_labels.py`

Volume CT mencapai jutaan sertifikat per hari. Kalau semua disimpan, basis
datamu akan meledak dan tidak ada gunanya. Karena itu penyaringan dilakukan
**di titik masuk**: hanya kandidat yang disimpan.

Dari basis data, alasan domain ini lolos:

```
filter_reason     = token:bima
matched_target_id = indosat-ooredoo-hutchison
```

Jalur yang menangkapnya adalah **jalur 1: token merek**. Di `targets.yaml`,
entri Indosat punya alias `bima`:

```yaml
- nama_kanonik: "Indosat Ooredoo Hutchison"
  domain_sah: ["ioh.co.id", "indosatooredoo.com", "im3.id"]
  alias: ["indosat", "im3", "myim3", "tri", "bima"]
  kategori: "telekomunikasi"
```

Pencocokannya memakai pola:

```python
r"(?<![a-z])bima(?![a-z])"
```

Dibaca: "bima" yang **tidak didahului huruf** dan **tidak diikuti huruf**.
Dalam `aktivasi-ulang-bima-mobile`, sebelum `bima` ada tanda hubung dan
sesudahnya ada tanda hubung — cocok.

Kenapa batasnya "bukan huruf" dan bukan "batas kata biasa"? Karena penyaru
memakai angka sebagai pemisah: `bima88.top` harus tertangkap. Batas kata
standar (`\b`) menganggap `bima88` satu kata, sehingga `bima88.top` justru
lolos. Sebaliknya, batas huruf menolak `perdana.co.id` untuk alias `dana`
(huruf `r` sebelum dan `a` sesudah) — persis yang kita mau.

Setelah cocok, kandidat masih harus melewati satu penjaga:

```python
if looks_machine_generated(haystack, m.start(), m.end()):
    continue
```

`looks_machine_generated()` di `random_labels.py` menolak kecocokan yang
sebenarnya kebetulan. Tiga aturannya:

1. **UUID** — token berada di dalam pola `8-4-4-4-12` heksadesimal.
2. **Heksadesimal murni** — label pembungkusnya seluruhnya `0-9a-f` dan
   panjangnya minimal 8 karakter.
3. **Selang-seling angka/huruf** — label ≥ 8 karakter dengan lebih dari dua
   pergantian antara gugus angka dan gugus huruf.

Aturan ketiga inilah yang paling banyak menolong. Contoh nyata dari log:

```
test-52d83bca.syd.prod.canaries.quickbeam.acm.aws.dev
```

Token `bca` ada di sana, didahului angka `3` sehingga penjaga batas huruf
tidak menolong. Tetapi label pembungkusnya `52d83bca` berganti kelas tiga
kali (`52`→`d`→`83`→`bca`), jadi ditolak.

Untuk domain kita, label pembungkus `bima` adalah `bima` sendiri (dibatasi
tanda hubung), jadi tidak ada yang mencurigakan. Lolos.

> **Angka untuk Bab V:** menerapkan ketiga aturan ini pada data yang sudah
> terkumpul mencoret **630 dari 3.248 domain (19,4%)** sebagai positif palsu.

## Tahap 3 — Penilai A memberi skor 60

**Berkas yang bekerja:** `src/scorers/rule.py`

Dari basis data:

```
score = 60,  duration_us = 52
sinyal:
  merek_di_subdomain  +30  'bima' pada subdomain 'aktivasi-ulang-bima-mobile',
                           domain utama 'web-pusat-id'
  kata_tempelan       +20  mobile
  penerbit_gratis     +10  CN=YR2,O=Let's Encrypt,C=US
```

Mari kita periksa satu per satu, karena penguji bisa menanyakan salah satunya.

**`merek_di_subdomain` (+30, bobot terbesar).** Domain terdaftarnya adalah
`web-pusat-id.biz.id`. Nama merek `bima` **tidak** ada di situ — adanya di
subdomain. Ini pola penyaruan paling khas: penyerang tidak bisa mendaftarkan
`bima.co.id` karena sudah dimiliki, tetapi subdomain bisa dibuat sesuka hati.
Peramban di ponsel memotong alamat yang panjang, sehingga korban hanya
melihat bagian depan: "aktivasi-ulang-bima-mobile...". Itulah kenapa bobotnya
paling besar.

**`kata_tempelan` (+20).** Kata `mobile` ada di daftar delapan kata berisiko
spesifikasi bagian 7 (`login`, `masuk`, `verifikasi`, `konfirmasi`, `secure`,
`mobile`, `update`, `akun`). Perhatikan `aktivasi` **tidak** dihitung — kata
itu tidak ada di daftar. Kalau penguji menanyakan kenapa, jawabannya jujur:
daftar itu diambil apa adanya dari spesifikasi agar tidak dituduh menyetel
daftar kata sampai hasilnya bagus. Menambah `aktivasi` akan menaikkan skor
domain ini, tetapi juga mengubah semua pengukuran sebelumnya.

**`penerbit_gratis` (+10).** Sertifikatnya dari Let's Encrypt — gratis dan
otomatis. Ini **bukan** tuduhan terhadap Let's Encrypt; ini sekadar fakta
bahwa hambatan biaya tidak ada. Bobotnya sengaja kecil karena mayoritas situs
sah juga memakainya.

Yang **tidak** menyala juga informatif:

- `jarak_edit` — `web-pusat-id.biz.id` tidak mirip domain sah Indosat mana
  pun. Betul: ini bukan typosquatting.
- `homoglyph` — semuanya ASCII biasa.
- `tld_tidak_lazim` — `.biz.id` **ada** di daftar akhiran lazim Indonesia,
  jadi tidak menyala. Ini contoh bagus keterbatasan: penyerang justru memakai
  akhiran Indonesia yang sah supaya terlihat lokal dan meyakinkan.
- `masa_berlaku_pendek` — 90 hari, normal.
- `subdomain_dalam` — kedalaman 1, jauh di bawah ambang 3.

Skor akhir 60 dari maksimum 140, dibatasi ke skala 0-100. Waktu proses **52
mikrodetik**.

## Tahap 4 — Penilai B memberi skor 30 (dan salah menebak target)

**Berkas yang bekerja:** `src/scorers/tokenize.py` dan `embedding.py`

Dari basis data:

```
score             = 30
kemiripan_kosinus = 0.5654
frasa             = "aktivasi ulang bima mobile pusat id"
target_terdekat   = bpjs-kesehatan       ← SALAH
teks_target       = "mobilejkn"
lantai, langit    = 0.38, 1.00
tiga_teratas:
  bpjs-kesehatan       0.5654
  dukcapil-kemendagri  0.4685
  smartfren            0.4327
```

**Langkah 1 — memecah jadi frasa.** `domain_ke_frasa()` membuang akhiran
publik (`.biz.id`), memecah pada tanda hubung dan titik, membuang label
infrastruktur (`www`, `api`, dan sejenisnya), lalu memecah kata yang menempel
memakai kosakata yang diketahui. Hasilnya:

```
aktivasi ulang bima mobile pusat id
```

Sekarang barulah model punya sesuatu yang bisa dibaca. Kalau langsung
diberikan `aktivasi-ulang-bima-mobile.web-pusat-id.biz.id`, model embedding
akan bingung — ia dilatih pada bahasa manusia, bukan nama host.

**Langkah 2 — hitung kemiripan.** Frasa diubah jadi vektor, lalu dibandingkan
dengan vektor semua teks target memakai kemiripan kosinus. Nilai tertinggi:
**0,5654**, terhadap teks `"mobilejkn"` milik BPJS Kesehatan.

**Langkah 3 — normalisasi.** Kemiripan mentah tidak boleh langsung dikali
100. Rumusnya:

```python
skala = (kemiripan - lantai) / (langit - lantai)
skor  = round(max(0, min(1, skala)) * 100)
```

Dengan lantai 0,38 dan langit 1,00:

```
(0,5654 - 0,38) / (1,00 - 0,38) = 0,299  →  skor 30
```

**Ini contoh kegagalan yang harus kamu bahas sendiri di sidang, jangan
tunggu ditanya.** Penilai B:

1. Memberi skor **rendah** (30) pada phishing yang nyata.
2. Menebak institusi yang **salah** — BPJS Kesehatan, bukan Indosat.

Penyebabnya jelas kalau dilihat dari frasanya: kata yang paling "bermakna"
di situ adalah `mobile`, dan `mobilejkn` (aplikasi BPJS) juga mengandung
`mobile`. Model menangkap kemiripan semantik pada kata umum, bukan pada nama
merek `bima`. Nama merek justru kata yang **paling tidak** punya makna
semantik — bagi model, `bima` hanyalah rangkaian huruf.

Inilah keterbatasan mendasar pendekatan embedding untuk tugas ini, dan
**inilah salah satu temuan penelitianmu**. Perbandingan tiga pendekatan tidak
harus berakhir dengan "yang paling canggih menang".

## Tahap 5 — Penilai C memberi skor 71

**Berkas yang bekerja:** `src/scorers/llm_scorer.py`, `src/llm/context.py`,
`src/llm/prompts/v1.txt`, `src/llm/adapters/openai_compatible.py`

Dari basis data:

```
score             = 71
duration_ms       = 13.533
model_id          = qwen3-nothink
prompt_version    = v1
institusi_tertuju = "Bima Mobile"
alasan            = "Domain meniru struktur nama institusi telekomunikasi
                     Indonesia (Bima Mobile) dengan penambahan ekstensi
                     .biz.id yang tidak resmi, serta struktur
                     'aktivasi-ulang-bima-mobile' yang menyerupai proses
                     layanan resmi, menunjukkan indikasi peniruan untuk
                     tujuan phishing."
```

**Konteks yang dikirim.** `bangun_konteks()` tidak mengirim seluruh 55
institusi. Karena penyaring sudah menyimpan `matched_target_id =
indosat-ooredoo-hutchison`, yang dikirim hanya Indosat plus tiga pembanding
dari kategori `telekomunikasi` (dipilih urut abjad supaya deterministik dan
bisa direplikasi). Prompt jadi jauh lebih pendek dan modelnya lebih fokus.

**Prompt yang dipakai (v1).** Bagian terpentingnya:

```
PENTING: domain resmi seperti tokopedia.com, bri.co.id, atau bni.co.id
WAJIB diberi skor 0 — itu domain aslinya, bukan penyaru.
```

Kalimat itu ada karena versi prompt sebelumnya ambigu: model menilai "apakah
ini institusi Indonesia" alih-alih "apakah ini **menyaru** institusi
Indonesia", sehingga `tokopedia.com` — domain resmi — mendapat skor 90.
Sekarang ada uji regresi otomatis (`pytest -m llm`) yang menjalankan model
sungguhan dan gagal kalau `tokopedia.com` mendapat skor di atas 10.

**Hasilnya.** Skor 71 — jauh di atas Penilai A (60) dan Penilai B (30). Dan
yang paling penting: **alasannya benar**. Model mengenali `bima` sebagai
layanan telekomunikasi Indonesia dan menangkap bahwa "aktivasi ulang"
menyerupai proses layanan resmi. Tidak ada aturan di sistemmu yang tahu apa
itu "aktivasi ulang".

**Harganya.** 13,5 detik untuk satu domain, dibandingkan 52 mikrodetik
Penilai A. Sekitar **260.000 kali lebih lambat**. Inilah angka yang membuat
perbandingan tiga pendekatanmu bermakna.

## Tahap 6 — Verifikasi pasif

**Berkas yang bekerja:** `src/verify/run.py` dan `passive.py`

Dari basis data:

```
dns_resolves    = 1
ip_addresses    = 104.21.62.244, 172.67.140.250,
                  2606:4700:3033::ac43:8cfa, 2606:4700:3035::6815:3ef4
http_status     = 200
final_url       = https://aktivasi-ulang-bima-mobile.web-pusat-id.biz.id/
page_title      = "Index of /"
screenshot_path = data\screenshots\aktivasi-ulang-bima-mobile...png
duration_ms     = 3.164
```

Urutan kerjanya:

1. **Resolusi DNS.** Domain menunjuk ke empat alamat, semuanya milik
   Cloudflare (`104.21.x`, `172.67.x`, dan dua IPv6 `2606:4700:`). Artinya
   situs asli disembunyikan di balik Cloudflare — lazim dipakai penyerang
   untuk menyulitkan pelacakan.
2. **Pemeriksaan etika.** Sebelum apa pun diambil, alamat hasil resolusi
   diperiksa: kalau mengarah ke jaringan privat, pengambilan dibatalkan.
   Keempat alamat di atas publik, jadi lanjut.
3. **HTTP GET.** Dicoba `https://` dulu, jatuh ke `http://` kalau gagal.
   Balasannya `200 OK`.
4. **Tangkapan layar** lewat peramban terkendali, konteks sekali pakai
   (tidak ada kuki yang bocor antar-situs), dengan pencegat rute yang
   membatalkan setiap permintaan bukan-GET.

**Judul halamannya menarik: `"Index of /"`.** Itu tampilan daftar direktori
bawaan server web — artinya saat kita memeriksa, halaman phishing-nya sudah
dicabut atau belum dipasang, menyisakan direktori kosong. Ini bukti nyata
kenapa Tahap 3 harus dikerjakan lebih dulu daripada penilai B dan C:
**situs phishing berumur pendek, dan tangkapan layarnya tidak bisa diambil
surut.**

Yang **tidak** dilakukan sistem, dan harus kamu tegaskan kalau ditanya:
tidak mengisi formulir, tidak mengirim kredensial, tidak memindai porta,
tidak menguji kerentanan, tidak mengklik apa pun. Satu kali muat halaman,
lalu tangkap layar. Semua ini bukan janji di dokumen — ditegakkan di kode
`src/ethics.py`, dan permintaan yang melanggar memunculkan `EthicsViolation`.

## Tahap 7 — Keunggulan waktu: masih kosong

**Berkas yang bekerja:** `src/blacklist/run.py`

Dari basis data:

```
blacklist_hits: (kosong)
```

Domain ini **belum muncul di daftar hitam mana pun**. Kita sudah melihatnya
sejak 26 Juli 2026 pukul 22:54 UTC, dan sampai sekarang OpenPhish, URLhaus,
PhishTank, dan Google Safe Browsing belum mendaftarkannya.

Inilah tesis skripsimu dalam satu contoh. Kalau nanti domain ini muncul di
salah satu daftar, rumusnya:

```python
lead = (acuan - first_seen).total_seconds() / 3600.0
```

dengan `acuan` = waktu terdaftar kalau sumbernya memberi tahu, atau waktu
kita mendeteksinya kalau tidak.

**Batasan yang wajib kamu sebut sendiri:** dari empat sumber, hanya PhishTank
yang memberi tahu **kapan** sebuah URL dilaporkan (`submission_time`). Tiga
sumber lain hanya memberi tahu bahwa domain itu ada di daftar **sekarang**.
Karena poll dijalankan harian, angka keunggulan waktu dari ketiga sumber itu
adalah **batas atas** — bisa melebih-lebihkan sampai satu interval poll (24
jam). Kolom `ketepatan` di `keunggulan-waktu.csv` menandai tiap baris sebagai
`eksak` atau `batas_atas`, jadi kamu bisa melaporkan keduanya terpisah.

## Ringkasan perjalanan

| Tahap | Berkas utama | Hasil |
|---|---|---|
| Sertifikat terbit | — | Let's Encrypt, 4 Juli 2026, 90 hari |
| Diambil dari log CT | `ingest/tiles.py`, `entries.py` | Ubin `x002/x996/678`, entri ke-143 |
| Nama diekstrak | `ingest/certs.py` | Dari SAN |
| Lolos penyaring | `filter/candidates.py` | `token:bima` → Indosat |
| Penilai A | `scorers/rule.py` | **60** dalam 52 µs |
| Penilai B | `scorers/embedding.py` | **30**, salah target (BPJS) |
| Penilai C | `scorers/llm_scorer.py` | **71**, alasan tepat, 13,5 detik |
| Verifikasi | `verify/passive.py` | HTTP 200, di balik Cloudflare, "Index of /" |
| Daftar hitam | `blacklist/run.py` | Belum terdaftar di mana pun |

Tiga penilai memberi 60, 30, dan 71 untuk domain yang sama. **Skornya
sengaja tidak digabung.** Perbedaan itulah datanya.

---

# Bagian 3 — Daftar perintah lengkap

Semua perintah dijalankan dari akar proyek
(`C:\Users\Acer\Documents\ct-phishing-monitor`) dengan venv aktif:

```bash
.venv\Scripts\activate
```

## 3.1 Menjalankan dan menghentikan pengumpul data

### Menjalankan terus-menerus

```bash
python -m src.ingest.run
```

**Fungsi:** memantau seluruh log CT tanpa henti, mengunduh ubin baru,
menyaring kandidat, menyimpannya.
**Kapan:** ini yang harus selalu hidup selama periode pengumpulan data.
**Lama:** selamanya. Hentikan dengan `Ctrl+C`.
**Normal di layar:**

```
10:12:39 INFO  Memantau 16 log (maks 8 bersamaan, 32 ubin/siklus):
10:12:40 INFO  [Let's Encrypt 'Willow2027h1'] siklus: 8038 entri, 5 kandidat
               (3 domain baru), 0 cert gagal, lag 125559
10:12:41 INFO  [IPng Networks 'Gouda2026h2'] KANDIDAT bri-verifikasi.xyz
               (target=bank-rakyat-indonesia, alasan=token:bri)
```

`lag` adalah berapa entri yang belum terkejar. Angka besar di awal itu wajar.
Baris `KANDIDAT` adalah temuan baru.

### Satu siklus lalu berhenti

```bash
python -m src.ingest.run --once
```

**Kapan:** memastikan semuanya masih bekerja setelah mengubah kode atau
konfigurasi.
**Lama:** 1-3 menit untuk 16 log.
**Normal:** diakhiri baris ringkasan:

```
Ringkasan: 50160 entri diproses, 19 kecocokan kandidat, 6 domain baru,
0 sertifikat gagal parse, 0 ubin dilewati.
```

Kalau `sertifikat gagal parse` bukan nol, ada yang salah dengan parser.

### Hanya satu log (untuk menelusuri masalah)

```bash
python -m src.ingest.run --once --log-filter halloumi
```

### Menjalankan otomatis tanpa terminal terbuka

```bash
powershell -ExecutionPolicy Bypass -File .\scripts\register_ingest_task.ps1 -StartNow
```

**Fungsi:** mendaftarkan ingest ke Windows Task Scheduler, berjalan saat
login dan hidup kembali kalau prosesnya mati.
**Kapan:** sekali saja, di awal periode pengumpulan data.
**Log-nya:** `data\logs\ingest-<tanggal>.log`

Mengelolanya:

```bash
Get-ScheduledTask -TaskName 'CT-Phishing-Monitor-Ingest'
Start-ScheduledTask -TaskName 'CT-Phishing-Monitor-Ingest'
Stop-ScheduledTask  -TaskName 'CT-Phishing-Monitor-Ingest'
```

Menghapus pendaftarannya:

```bash
powershell -ExecutionPolicy Bypass -File .\scripts\register_ingest_task.ps1 -Unregister
```

## 3.2 Memeriksa kesehatan sistem

### Ringkasan isi basis data

```bash
python -m src.ingest.stats
```

**Fungsi:** menampilkan jumlah sertifikat, kandidat per target, posisi baca
tiap log, dan kandidat terbaru.
**Kapan:** tiap hari. Ini pemeriksaan rutinmu.
**Lama:** instan.
**Yang harus diperhatikan:** kolom `lag` per log. Kalau terus membesar dari
hari ke hari, ingest tidak mengejar.

### Memeriksa penyedia model bahasa

```bash
python -m src.llm.health
```

**Fungsi:** menampilkan konfigurasi aktif lalu mencoba menghubungi penyedia.
**Kapan:** setelah mengubah `.env`, dan **wajib** saat API kampus tersedia.
**Lama:** beberapa detik.
**Normal:**

```
Konfigurasi aktif (dari .env):
  LLM_PROVIDER   = openai_compatible
  LLM_BASE_URL   = http://localhost:11434/v1
  LLM_MODEL      = qwen3-nothink
  PROMPT_VERSION = v1

Menghubungi openai_compatible / qwen3-nothink ...
OK — penyedia dapat dihubungi.
```

## 3.3 Menjalankan tiap penilai

### Penilai A — aturan berbobot

```bash
python -m src.scorers.run_rule           # hanya yang belum dinilai
python -m src.scorers.run_rule --all     # nilai ulang semuanya
```

**Kapan:** setiap kali ada kandidat baru, atau setelah mengubah bobot/sinyal.
**Lama:** ±3 detik untuk 2.600 kandidat.
**Normal:**

```
Penilai A selesai: 2612 kandidat dinilai.
Waktu proses median: 38 us (p95 66 us, total 0.11 s)
```

### Penilai B — embedding semantik

```bash
python -m src.scorers.run_embedding
python -m src.scorers.run_embedding --model intfloat/multilingual-e5-large
```

**Lama:** ±15 detik (12 detik memuat model + 4 detik menilai 2.600 kandidat).
Pertama kali menjalankan model baru akan mengunduh dulu — MiniLM ±470 MB,
e5-large ±2,2 GB.
**Normal:**

```
Penilai B selesai: 2612 kandidat, model sentence-transformers/paraphrase-...
Waktu proses per kandidat — median 1.58 ms, total 4.4 s
```

### Penilai C — model bahasa

```bash
python -m src.scorers.run_llm                    # semua yang belum dinilai
python -m src.scorers.run_llm --limit 100        # sebagian saja
python -m src.scorers.run_llm --domain contoh.com  # satu domain (pemeriksaan)
```

**Lama:** **±10,5 detik per kandidat**. Untuk 2.600 kandidat: **7-8 jam**.
Jalankan semalaman.
**Normal:**

```
Penilai C: provider=openai_compatible model=qwen3-nothink prompt=v1
2612 kandidat (0 sudah ada di cache), kelompok 8, konkurensi 2

Selesai: 2612 dinilai, 0 dari cache, 0 belum_dinilai.
Latensi per kandidat — median 10515 ms, min 4922 ms, maks 11350 ms
```

Kalau `belum_dinilai` besar, lihat Bagian 6.

### Membandingkan dua model embedding

```bash
python -m src.scorers.compare_embedding --limit 400 --csv data/exports/embedding-banding.csv
```

**Fungsi:** menilai kandidat yang sama dengan dua model, melaporkan waktu
proses, sebaran skor, korelasi peringkat, dan domain yang paling berbeda
penilaiannya.
**Kapan:** sekali, hasilnya masuk Bab V. Ulangi kalau menambah model.
**Lama:** ±1 menit kalau model sudah terunduh.

### Mengkalibrasi model embedding baru

```bash
python -m src.scorers.calibrate_embedding --model <nama-model>
```

**Fungsi:** mengukur rentang kerja kemiripan model lalu mencetak konstanta
yang harus disalin ke `KALIBRASI` di `src/scorers/embedding.py`.
**Kapan:** **wajib** sebelum memakai model embedding yang belum pernah
dipakai. Tanpa ini skornya bisa menumpuk di satu ujung.

### Melihat dan mengekspor hasil penilaian

```bash
python -m src.scorers.report --top 30
python -m src.scorers.report --scorer llm --min-score 71
python -m src.scorers.report --target bank-central-asia --top 20
python -m src.scorers.report --scorer rule --csv data/exports/penilai-a.csv
```

**Kapan:** kapan saja kamu ingin melihat temuan tanpa membuka dasbor.

### Menilai ulang dengan model lain

```bash
python -m src.llm.rescore --provider openai_compatible --model <nama-model>
```

**Fungsi:** menilai kandidat yang sudah ada memakai model berbeda, hasilnya
disimpan **berdampingan** dengan hasil model lama.
**Kapan:** saat API kampus tersedia — inilah cara mendapat perbandingan
antar-model tanpa mengulang pengumpulan data.

## 3.4 Verifikasi dan poll daftar hitam

### Verifikasi pasif

```bash
python -m src.verify.run                          # batch default (50)
python -m src.verify.run --limit 100 --min-score 60
python -m src.verify.run --no-screenshot          # DNS + HTTP saja, cepat
python -m src.verify.run --recheck                # periksa ulang yang lama
```

**Fungsi:** resolusi DNS, HTTP GET, tangkapan layar. Kandidat berskor Penilai
A tertinggi dikerjakan lebih dulu.
**Kapan:** **tiap hari.** Situs phishing berumur pendek; menunda berarti
kehilangan bukti.
**Lama:** ±9,5 detik per kandidat dengan tangkapan layar, empat sekaligus →
±2 menit untuk 50 kandidat. Tanpa tangkapan layar jauh lebih cepat.
**Normal:**

```
Memverifikasi 50 kandidat (skor >= 30, konkurensi 4)
  [ 75] konfirmasi-dana10jt-20jtgrtiss.pages.dev  HTTP 403
  [ 60] aktivasi-ulang-bima-mobile.web-pusat-...  HTTP 200  [screenshot]

Selesai: 50 diperiksa, 46 resolve DNS, 31 membalas HTTP 2xx/3xx,
28 tangkapan layar.
Waktu median per kandidat: 9520 ms
```

Banyak yang tidak resolve DNS itu **normal dan bermakna** — domain phishing
sering sudah mati sebelum sempat diperiksa.

### Poll daftar hitam

```bash
python -m src.blacklist.run                  # semua sumber
python -m src.blacklist.run --source openphish
python -m src.blacklist.run --force          # abaikan jeda harian
```

**Kapan:** tiap hari. Ada pengaman agar tidak lebih sering dari 24 jam
kecuali dipaksa `--force`.
**Lama:** ±1 menit.
**Normal:**

```
Mencocokkan 2612 kandidat dengan daftar hitam...
  openphish        300 entri diperiksa, 0 cocok dengan kandidat kita
  phishtank    GAGAL: PHISHTANK_APP_KEY kosong — sumber dilewati
  urlhaus        15971 entri diperiksa, 0 cocok dengan kandidat kita
  gsb          GAGAL: GSB_API_KEY kosong — sumber dilewati

0 kecocokan baru dicatat.
```

**Nol kecocokan itu wajar, bahkan diharapkan** — kandidatmu memang belum
sempat masuk daftar hitam. Itu justru inti penelitiannya. Yang tidak wajar
adalah kalau sumbernya gagal diambil terus-menerus.

## 3.5 Pelabelan manual dan dasbor

```bash
python -m src.api.app
```

Lalu buka `http://127.0.0.1:8000`.

| Halaman | Isi |
|---|---|
| `/` | Daftar kandidat, dapat diurut per penilai, disaring per target, per label, atau hanya yang hidup |
| `/domain/<id>` | Detail: metadata sertifikat, skor ketiga penilai berdampingan, sinyal Penilai A yang menyala, alasan Penilai C, hasil verifikasi, tangkapan layar |
| `/label` | Antrean pelabelan: satu kandidat sekaligus, dengan tombol phishing / bukan / tidak dapat dipastikan dan kolom alasan |
| `/metrik` | Ringkasan angka dan tombol menghasilkan ulang seluruh CSV |

**Kapan:** pelabelan manual sebaiknya dicicil tiap hari, jangan menumpuk.
Kebenaran acuanmu bergantung pada ini.
**Hentikan** dengan `Ctrl+C` di terminal.

> **Penting soal pelabelan:** gunakan "tidak dapat dipastikan" dengan jujur.
> Label itu **dikeluarkan sepenuhnya** dari perhitungan metrik, bukan
> dianggap negatif — supaya penilai tidak dihukum pada kasus yang kamu
> sendiri tidak bisa putuskan. Memaksakan tebakan justru merusak angkamu.

## 3.6 Ekspor data untuk analisis

```bash
python -m src.export                      # tujuh berkas sekaligus
python -m src.export --only metrik        # satu saja
python -m src.export --out-dir hasil/     # ke direktori lain
```

**Lama:** beberapa detik.

| Berkas | Isi | Dipakai untuk |
|---|---|---|
| `metrik-ambang.csv` | Presisi, recall, F1 tiap penilai pada 21 ambang | Kurva presisi-recall Bab V |
| `waktu-proses.csv` | Median dan persentil waktu proses per penilai | Perbandingan biaya komputasi |
| `penilai-c-per-model.csv` | Latensi dan token Penilai C per model | Perbandingan antar-model bahasa |
| `keunggulan-waktu.csv` | Selisih jam terhadap tiap sumber daftar hitam | Klaim deteksi lebih dini |
| `b-tangkap-a-lolos.csv` | Kandidat yang tertangkap B tetapi lolos A | Bukti pendekatan saling melengkapi |
| `kesepakatan.csv` | Matriks kesepakatan antar-penilai + kappa Cohen | Analisis perbedaan pendekatan |
| `perbandingan-model.csv` | Perbandingan antar-model bila lebih dari satu | Bab V tambahan |

**Normal:**

```
  metrik                 -> data\exports\metrik-ambang.csv  (63 baris)
  waktu                  -> data\exports\waktu-proses.csv  (3 baris)
  ...
Catatan: akurasi sengaja TIDAK diekspor (ketimpangan kelas ekstrem).
```

## 3.7 Migrasi dan pencadangan basis data

```bash
python -m src.migrate --dry-run      # lihat rencana, tidak mengubah apa pun
python -m src.migrate                # jalankan, dengan cadangan otomatis
```

**Fungsi:** menambahkan kolom/tabel baru tanpa merusak data. Cadangan
otomatis ditulis ke `data/backups/ct-<tanggal>-<jam>.sqlite3`.
**Kapan:** setelah menarik perubahan kode yang menyentuh skema.

Mencadangkan manual sebelum melakukan sesuatu yang berisiko:

```bash
python -c "from src.migrate import backup; from src.config import get_settings; print(backup(get_settings().db_url))"
```

Memulihkan dari cadangan: hentikan semua proses, lalu salin berkasnya
kembali ke `data\ct.sqlite3`.

### Menerapkan ulang penyaring

```bash
python -m src.filter.refilter --dry-run    # hitung saja
python -m src.filter.refilter              # tandai positif palsu
python -m src.filter.refilter --restore    # kembalikan yang kini lolos lagi
```

**Fungsi:** menerapkan penyaring versi sekarang ke domain yang sudah
tersimpan. Yang tidak lolos **ditandai**, bukan dihapus.
**Kapan:** setelah mengubah `targets.yaml` atau aturan penyaring.
**Normal:**

```
Domain diperiksa        : 3248
Baru tersaring keluar   : 27
Kandidat aktif sekarang : 2618
Total tersaring keluar  : 630
```

## 3.8 Menjalankan uji

```bash
pytest                   # semua (±26 detik, termasuk uji model sungguhan)
pytest -m "not llm"      # tanpa model bahasa (±2 detik)
pytest -m llm            # hanya uji regresi model sungguhan
pytest tests/test_rule_scorer.py -v    # satu berkas, rinci
```

**Jumlah uji saat ini: 185.** Kalau ada yang gagal setelah kamu mengubah
kode, **jangan diabaikan** — banyak di antaranya adalah uji regresi untuk
cacat yang pernah benar-benar terjadi.

Uji yang paling penting untuk kamu ketahui:

| Berkas uji | Melindungi apa |
|---|---|
| `test_ethics.py`, `test_ratelimit.py` | Batas etika bagian 11 dan pengendalian laju |
| `test_llm_regresi_model.py` | Prompt tidak kembali ambigu (`tokopedia.com` tetap 0) |
| `test_regresi_tinjauan.py` | Enam cacat serius yang pernah ditemukan tinjauan |
| `test_random_labels.py` | Positif palsu heksadesimal/UUID tetap ditolak |
| `test_embedding_norm.py` | Kalibrasi per model tidak menjenuhkan skor |

## 3.9 Rutinitas harian yang disarankan

**Tiap pagi (±5 menit):**

```bash
python -m src.ingest.stats
```

Lihat apakah `lag` membesar dan berapa kandidat baru semalam.

**Tiap siang (±10 menit):**

```bash
python -m src.scorers.run_rule
python -m src.scorers.run_embedding
python -m src.verify.run --limit 50
python -m src.blacklist.run
```

Beri skor kandidat baru, verifikasi yang berskor tinggi selagi situsnya masih
hidup, cocokkan dengan daftar hitam.

**Tiap sore (±20 menit, ini yang paling berharga):**

```bash
python -m src.api.app
```

Buka `/label` dan labeli 20-30 kandidat. Kebenaran acuanmu dibangun di sini,
sedikit demi sedikit. Menunda pelabelan sampai akhir adalah kesalahan paling
mahal yang bisa kamu buat — tangkapan layarnya masih ada, tetapi konteksmu
sudah hilang.

**Tiap malam:**

```bash
python -m src.scorers.run_llm
```

Biarkan berjalan semalaman.

**Tiap minggu:**

```bash
python -m src.export
```

Lalu salin `data/exports/*.csv` ke tempat aman dan lihat apakah angkanya
bergerak masuk akal.

---

# Bagian 4 — Keputusan teknis dan alasannya

Format tiap keputusan: **apa yang dipilih**, **apa alternatifnya**, **kenapa
yang ini**, dan **apa harganya**. Bagian terakhir yang paling penting —
penguji menghargai orang yang tahu harga pilihannya.

## 4.1 Pengambil ubin CT: Python murni, bukan perkakas Go

**Dipilih:** menulis sendiri pengambil ubin static-ct-api dalam Python
(`httpx` untuk HTTP, parsing biner manual).

**Alternatif:** memakai perkakas berbasis Go (ekosistem CT jauh lebih matang
di Go) sebagai proses pembantu yang mengeluarkan JSON, lalu Python membacanya.

**Kenapa Python murni:**

1. **Jalur bacanya memang sederhana.** static-ct-api dirancang sebagai berkas
   statis di balik HTTP GET. Tidak ada negosiasi protokol, tidak ada
   autentikasi, tidak ada bentuk permintaan rumit. Satu-satunya kesulitan
   adalah parsing biner `TileLeaf`, dan itu terspesifikasi ketat di C2SP —
   selesai dalam ±100 baris.
2. **Replikasi.** Penguji atau peneliti lain cukup `pip install -r
   requirements.txt`. Tidak perlu memasang toolchain Go, apalagi di Windows
   tanpa WSL.
3. **Instrumentasi.** Bab V butuh waktu proses, posisi baca, dan pencatatan
   per tahap. Semua itu jauh lebih mudah dikontrol di kode sendiri daripada
   mem-parse keluaran proses eksternal.

**Harganya:** kalau kelak butuh verifikasi bukti kriptografis (memverifikasi
bahwa entri benar-benar ada di pohon Merkle), implementasi Go yang matang
akan lebih cepat dipakai. Tetapi itu di luar lingkup — sistem ini monitor
deteksi, bukan auditor log.

**Bukti bahwa keputusannya benar:** lebih dari 100 ribu entri live diproses
dengan **nol kegagalan urai**.

## 4.2 SQLite, bukan PostgreSQL

**Dipilih:** SQLite dengan mode WAL dan `busy_timeout` 30 detik.

**Alternatif:** PostgreSQL.

**Kenapa SQLite:**

1. **Volume sesuai.** Yang disimpan hanya **kandidat**, bukan seluruh arus
   CT. Setelah berhari-hari berjalan, basis datanya masih di bawah 5 MB
   dengan 3.248 domain. SQLite nyaman sampai puluhan gigabyte.
2. **Nol administrasi.** Tidak ada server yang harus hidup, tidak ada kata
   sandi, tidak ada porta. Untuk penelitian satu orang di satu laptop, server
   basis data adalah beban tanpa manfaat.
3. **Replikasi mudah.** Seluruh basis data adalah satu berkas. Mencadangkan =
   menyalin berkas. Mengirim data ke pembimbing = mengirim satu berkas.

**Yang harus disiapkan:** SQLite mengunci saat menulis. Karena banyak proses
menyentuh basis data yang sama (ingest, penilai, verifikator, dasbor), dua
pengaturan wajib:

```python
cursor.execute("PRAGMA journal_mode=WAL")      # pembaca tidak memblokir penulis
cursor.execute("PRAGMA busy_timeout=30000")    # tunggu 30 detik, jangan langsung gagal
```

`WAL` (Write-Ahead Logging) membuat pembaca dan penulis bisa berjalan
bersamaan. `busy_timeout` membuat proses menunggu alih-alih langsung
melempar "database is locked".

**Harganya:** kalau kelak ingin menyimpan **semua** sertifikat (bukan hanya
kandidat) atau menjalankan banyak penilai di banyak mesin, harus pindah ke
PostgreSQL. Karena memakai SQLAlchemy, perpindahannya hanya mengubah
`DB_URL`. Batas praktisnya kira-kira di jutaan baris atau saat butuh penulis
serentak dari beberapa mesin.

## 4.3 Penilai A: aturan berbobot, bukan machine learning

**Dipilih:** delapan sinyal dengan bobot tetap yang ditentukan di muka.

**Alternatif:** melatih pengklasifikasi (regresi logistik, random forest,
gradient boosting) atas fitur yang sama.

**Kenapa aturan berbobot:**

1. **Tidak ada data latih di awal.** Machine learning butuh contoh berlabel.
   Di awal penelitian kamu punya nol label. Kalaupun nanti punya, jumlahnya
   ratusan — terlalu sedikit untuk melatih model yang bisa dipertahankan.
2. **Ketimpangan kelas ekstrem.** Sebagian besar kandidat bukan phishing.
   Pengklasifikasi yang dilatih pada data begini cenderung menebak "bukan"
   untuk semuanya dan tetap terlihat bagus di metrik yang salah.
3. **Dapat dijelaskan.** Ini bukan alasan estetis, ini alasan metodologis:
   Penilai A berfungsi sebagai **garis dasar yang transparan**. Kalau garis
   dasarnya kotak hitam, perbandingan tiga pendekatan kehilangan maknanya —
   kamu jadi membandingkan tiga kotak hitam.
4. **Spesifikasi memintanya.** Bobotnya diambil apa adanya dari tabel bagian
   7, tidak disetel ulang. Ini melindungimu dari tuduhan menyetel bobot
   sampai hasilnya bagus.

**Harganya:** bobotnya tidak optimal. Hampir pasti ada kombinasi bobot yang
memberi F1 lebih tinggi pada datamu. Tetapi bobot yang dioptimalkan pada
datamu sendiri, tanpa himpunan uji terpisah, adalah *overfitting* — dan
penguji berhak menanyakannya.

**Kalau ditanya "kenapa tidak dicoba saja ML sebagai pembanding keempat?"**
Jawaban jujur: karena label yang tersedia terlalu sedikit, dan menambah
lengan keempat yang lemah akan mengaburkan perbandingan tiga lengan yang
menjadi inti penelitian. Itu pekerjaan lanjutan yang layak, bukan bagian
dari skripsi ini.

## 4.4 Skor ketiga penilai disimpan terpisah

**Dipilih:** tiap penilai menulis barisnya sendiri di tabel `scores` dengan
kolom `scorer`. Tidak ada skor gabungan di mana pun.

**Alternatif:** menggabungkan menjadi satu angka (rata-rata, rata-rata
berbobot, atau voting) untuk memudahkan pengurutan.

**Kenapa terpisah:**

1. **Perbandingan ketiganya adalah inti penelitian.** Judul skripsimu
   memuat "Perbandingan Pendekatan Berbasis Aturan, Embedding Semantik, dan
   Model Bahasa". Menggabungkan skornya berarti menghapus variabel yang
   sedang diteliti.
2. **Bobot penggabungan tidak punya dasar.** Kalau digabung, berapa bobot
   masing-masing? Setiap pilihan adalah asumsi tanpa bukti, dan asumsi itu
   akan menentukan hasilnya.
3. **Ketidaksepakatan adalah datanya.** Domain di Bagian 2 mendapat 60, 30,
   dan 71. Rata-ratanya 53,7 — angka yang tidak memberi tahu apa pun. Yang
   informatif justru fakta bahwa Penilai B gagal sementara Penilai C berhasil.

Matriks kesepakatan di `kesepakatan.csv` mengukur ketidaksepakatan ini
memakai proporsi sepakat **dan** kappa Cohen. Kappa dipakai karena
memperhitungkan kesepakatan yang terjadi kebetulan — penting justru karena
kelas positifnya sangat jarang, sehingga dua penilai yang sama-sama menebak
"bukan" akan terlihat sangat sepakat padahal tidak berarti apa-apa.

## 4.5 Normalisasi embedding dikalibrasi per model

**Dipilih:** setiap model punya konstanta `(lantai, langit)` sendiri, hasil
pengukuran empiris.

**Alternatif:** satu jendela normalisasi untuk semua model, atau langsung
`skor = kemiripan × 100`.

**Kenapa per model — ini temuan, bukan sekadar keputusan:**

Diukur atas 400 kandidat nyata dari log CT:

| Model | p5 | p50 | p99 | lebar rentang |
|---|---|---|---|---|
| MiniLM-L12-v2 | 0,38 | 0,66 | 1,00 | 0,62 |
| multilingual-e5-large | 0,81 | 0,84 | 0,91 | **0,13** |

Seluruh rentang kerja e5-large hanya selebar 0,13. Dengan jendela tunggal
`[0,30 , 0,85]` yang cocok untuk MiniLM, hasilnya:

- **100% kandidat e5 mendapat skor ≥ 71**
- skor median **99**
- ratusan kandidat bernilai persis 100

Semua kandidat menumpuk di batas atas. Resolusi peringkat hilang sama sekali,
dan kurva presisi-recall menjadi garis tanpa makna.

Setelah dikalibrasi `[0,81 , 0,91]`, sebaran e5 menjadi wajar: median 34,
140 dari 400 di atas 41, 38 di atas 71.

**Kenapa `kemiripan × 100` salah:** pada model multibahasa, dua frasa yang
sama sekali tidak berkaitan tetap menghasilkan kemiripan 0,2-0,4. Dengan
perkalian langsung, domain netral mendapat skor 30-an dan kurva
presisi-recall menyesatkan.

**Harganya:** konstanta kalibrasi bergantung pada populasi kandidatmu. Kalau
komposisi kandidat berubah drastis, kalibrasi perlu diukur ulang. Karena itu
`kemiripan_kosinus` mentah **selalu disimpan** di `details_json`, sehingga
kalibrasi bisa diulang tanpa menghitung ulang embedding. Perintahnya:
`python -m src.scorers.calibrate_embedding`.

**Yang perlu kamu tahu untuk membela ini:** normalisasi monoton tidak
mengubah urutan peringkat, jadi tidak mengubah kurva presisi-recall **secara
teori**. Yang merusak adalah **penjepitan di batas**: ketika ratusan kandidat
bernilai persis 100, urutannya menjadi seri dan informasi peringkat benar-benar
hilang. Itulah yang diperbaiki kalibrasi.

## 4.6 Presisi-recall-F1, bukan akurasi

**Dipilih:** presisi, recall, F1, dan kurva presisi-recall. Akurasi **tidak
pernah** diekspor — kodenya bahkan tidak menghitungnya.

**Alternatif:** melaporkan akurasi seperti kebanyakan paper klasifikasi.

**Kenapa:**

Ketimpangan kelasnya ekstrem. Dari 2.618 kandidat, yang benar-benar phishing
mungkin puluhan. Anggaplah 50 dari 2.618 (1,9%).

Sekarang bayangkan penilai paling bodoh yang mungkin: **selalu menjawab
"bukan phishing"**. Akurasinya:

```
2.568 / 2.618 = 98,1%
```

Akurasi 98% dari sistem yang tidak mendeteksi apa pun. Angka itu bukan hanya
tidak berguna — ia **menyesatkan**, dan penguji yang teliti akan langsung
menangkapnya.

Presisi dan recall tidak bisa ditipu begitu:

- **Presisi** = dari yang ditandai phishing, berapa persen benar? (mengukur
  seberapa banyak alarm palsu)
- **Recall** = dari seluruh phishing yang ada, berapa persen tertangkap?
  (mengukur seberapa banyak yang terlewat)
- **F1** = rata-rata harmonik keduanya.

Penilai bodoh tadi mendapat recall 0% — langsung ketahuan.

`metrik-ambang.csv` menghitung ketiganya pada 21 ambang (0, 5, 10, ..., 100)
sehingga kamu bisa menggambar kurva presisi-recall penuh, bukan satu titik.

**Hal yang sama berlaku untuk waktu proses:** selalu **median**, tidak pernah
rata-rata. Server bersama menghasilkan pencilan — satu panggilan yang
tertahan 5 menit akan mengangkat rata-rata secara menyesatkan. Median tidak
terpengaruh.

## 4.7 fastembed menggantikan sentence-transformers

**Dipilih:** lapisan backend yang otomatis memilih; di mesin ini yang terpakai
`fastembed` (ONNX Runtime).

**Alternatif:** memaksa `sentence-transformers` (yang disebut spesifikasi),
atau mematikan proteksi Windows.

**Kenapa:**

Memuat `sentence-transformers` di mesin ini **gagal**, bukan karena kesalahan
kode:

```
OSError: [WinError 4551] An Application Control policy has blocked this file.
Error loading ...\torch\lib\torch_python.dll
```

Windows Application Control (Smart App Control) memblokir DLL PyTorch yang
tidak bertanda tangan tepercaya. Mematikannya adalah perubahan keamanan
tingkat sistem — dan pada Windows 11, menyalakannya kembali **menuntut
pemasangan ulang sistem operasi**. Tidak sepadan.

`fastembed` memakai ONNX Runtime, yang bertanda tangan Microsoft dan lolos
kebijakan. Yang penting: **bobot modelnya sama persis** — checkpoint
HuggingFace yang identik, hanya mesin inferensinya berbeda.

**Kenapa ini tetap sahih secara ilmiah:** yang menentukan hasil adalah bobot
model, bukan pustaka yang menjalankannya. Vektor yang dihasilkan sama.
Lapisan `embedding_backend.py` mencoba `sentence-transformers` lebih dulu dan
hanya jatuh ke `fastembed` bila gagal, sehingga di lingkungan yang mengizinkan
torch, hasilnya dapat direplikasi persis dengan pustaka yang disebut
spesifikasi.

**Kalau penguji bertanya "kenapa menyimpang dari spesifikasi":** jawab bahwa
ini kendala lingkungan yang terdokumentasi, bukan pilihan desain, dan
arsitekturnya sengaja dibuat agar kembali ke pustaka aslinya tanpa mengubah
kode.

## 4.8 Google Safe Browsing v5, bukan v4

**Dipilih:** v5 `hashes:search`.

**Alternatif:** v4 `threatMatches:find`, yang jauh lebih sederhana dipakai
(kirim URL, dapat jawaban).

**Kenapa v5:**

1. **v4 sudah usang dan dukungannya berakhir 31 Maret 2027** — di tengah atau
   setelah periode pengumpulan datamu. Kalau memakai v4, sistemmu bisa
   berhenti bekerja di tengah penelitian, dan itu kehilangan data permanen.
2. **Privasi.** v5 berbasis awalan hash: klien menghitung SHA-256 dari
   ekspresi URL, mengirim hanya **4 byte pertama**, lalu server mengembalikan
   hash penuh yang cocok dengan awalan itu. Pencocokan akhir dilakukan lokal.
   Artinya domain yang kamu tanyakan **tidak pernah terkirim utuh** ke Google.
   Untuk penelitian yang mengamati domain pihak ketiga, ini keuntungan etis
   yang layak disebut di Bab III.

**Harganya:** implementasinya lebih rumit. Harus membangun ekspresi URL sesuai
aturan kanonikalisasi Safe Browsing (sampai lima sufiks host), menghitung
hash, memetakan hasilnya kembali ke domain asal. Satu jebakan yang sempat
terjadi: beberapa kandidat menghasilkan ekspresi yang **identik** (apex,
`www`, dan subdomain sering muncul bersama pada satu sertifikat), sehingga
pemetaan harus ke **himpunan** domain, bukan satu domain. Kalau tidak,
kecocokan bisa tercatat pada domain saudara yang salah.

## 4.9 Tanda tangan checkpoint tidak diverifikasi

**Dipilih:** hanya membaca ukuran pohon dari checkpoint, tidak memverifikasi
tanda tangannya.

**Kenapa:** sistem ini monitor **deteksi**, bukan auditor log. Verifikasi
tanda tangan melindungi dari log yang berbohong tentang isinya — ancaman yang
relevan bagi auditor CT, bukan bagi pemantau phishing. Dampak terburuk kalau
ukuran pohonnya keliru: kita menunggu ubin yang belum ada, lalu mencoba lagi.

**Ini keterbatasan yang harus kamu sebut sendiri**, jangan tunggu ditanya.
Ditulis eksplisit di docstring `src/ingest/checkpoint.py`.

## 4.10 Mulai dari ekor log, bukan dari awal

**Dipilih:** saat pertama kali melihat sebuah log, mulai membaca dari posisi
`ukuran_pohon - 2 ubin` (512 entri terakhir).

**Alternatif:** mulai dari indeks 0 dan membaca seluruh sejarah log.

**Kenapa:** log CT berisi ratusan juta hingga miliaran entri. Membaca
seluruhnya akan memakan waktu berbulan-bulan dan bandwidth yang tidak sopan
terhadap operator sukarela. Yang dicari penelitianmu adalah **deteksi dini** —
sertifikat yang baru terbit, bukan arsip.

**Harganya:** sertifikat yang terbit sebelum sistem dinyalakan tidak akan
pernah terlihat. Inilah alasan Tahap 1 dikerjakan paling awal dan kenapa
setiap hari ingest mati adalah data yang hilang permanen.

## 4.11 Penyaring berorientasi recall

**Dipilih:** ambang penyaringan longgar; lebih baik kelebihan kandidat
daripada kehilangan.

**Kenapa:** penyaring bukan pengambil keputusan. Tugasnya menyempitkan jutaan
sertifikat per hari menjadi ribuan kandidat yang **layak dinilai**. Memeringkat
adalah tugas ketiga penilai. Domain yang tidak lolos penyaring tidak akan
pernah dinilai siapa pun — kesalahan di sini tidak bisa diperbaiki di tahap
mana pun setelahnya.

**Harganya, dan sebutkan ini sendiri:** ada positif palsu yang jelas benign.
`genius.com` tertangkap karena berjarak satu edit dari `jenius.com`.
`ticket.example.org` tertangkap karena `ticket` berjarak satu dari `tiket`.
Ini disengaja, dan penilai memberi skor rendah pada keduanya.

---

# Bagian 5 — Pertanyaan penguji

Lima belas pertanyaan yang paling mungkin muncul, dengan jawaban yang benar
dan jujur. Yang ditandai **⚠ tidak enak** adalah yang paling mungkin membuat
tergagap kalau tidak disiapkan.

---

### 1. "Bagian mana dari kode ini yang kamu tulis sendiri?"

Sekitar 4.700 baris di `src/`, tetapi tidak semuanya kontribusi. Yang
merupakan kontribusi penelitian sekitar 1.900 baris:

- **Pengambil ubin static-ct-api** (`ingest/tiles.py`, `entries.py`,
  `checkpoint.py`, 203 baris) — implementasi sendiri dari spesifikasi C2SP,
  karena pustaka Python untuk arsitektur ini belum matang.
- **Penyaring kandidat** (`filter/candidates.py`, `random_labels.py`, 332
  baris) — aturan pencocokan untuk pola penyaruan institusi Indonesia.
- **Tiga penilai** (`scorers/rule.py`, `embedding.py`, `tokenize.py`,
  `llm_scorer.py`, 555 baris).
- **Pengukuran keunggulan waktu** (`blacklist/`, 369 baris).
- **Instrumen metrik** (`export.py`, 385 baris).
- **Penegakan batas etika** (`ethics.py`, 318 baris).
- **`data/targets.yaml`** — daftar 55 institusi, dikurasi manual.

Sisanya perancah: konfigurasi, migrasi, antarmuka web, adaptor HTTP.

Pustaka yang dipakai apa adanya: `cryptography` untuk mengurai X.509,
`httpx` untuk HTTP, `SQLAlchemy` untuk basis data, `sentence-transformers`/
`fastembed` untuk embedding, `Playwright` untuk tangkapan layar, `rapidfuzz`
untuk jarak edit.

---

### 2. ⚠ "Bagaimana kamu tahu ini bukan sekadar tebakan?"

Tiga lapis bukti.

**Pertama, kebenaran acuan dari luar sistem.** Kemunculan di daftar hitam
(OpenPhish, PhishTank, URLhaus, Google Safe Browsing) sama sekali tidak
dipengaruhi sistem ini. Kalau domain yang saya tandai berskor tinggi kemudian
muncul di sana, itu konfirmasi independen.

**Kedua, pelabelan manual dengan bukti.** Untuk kandidat yang tidak pernah
masuk daftar hitam, saya melihat tangkapan layarnya sendiri dan memberi label
beserta alasan tertulis. Label "tidak dapat dipastikan" tersedia dan
**dikeluarkan sepenuhnya** dari metrik — saya tidak memaksakan tebakan.

**Ketiga, dan ini yang terpenting: saya tidak melaporkan akurasi.** Karena
ketimpangan kelas ekstrem, penilai yang selalu menjawab "bukan phishing"
akan mendapat akurasi 98%. Saya melaporkan presisi, recall, F1, dan kurva
presisi-recall pada 21 ambang. Penilai yang menebak tidak bisa lolos dari
metrik itu.

**Batasannya, dan saya sebutkan sendiri:** kandidat yang belum berlabel dan
belum masuk daftar hitam saya hitung sebagai negatif. Asumsi ini ditandai
eksplisit di kolom `basis_label` dengan nilai `diasumsikan_negatif`. Kalau
pelabelan manual saya belum menyeluruh, asumsi ini menaikkan presisi secara
semu. Karena itu angka presisi harus dibaca bersama proporsi label yang
sudah benar-benar diperiksa.

---

### 3. ⚠ "Kenapa sistemmu melewatkan kasus ini?" (penguji menyodorkan contoh)

Jawaban jujurnya bergantung tahap mana yang gagal, dan sistemnya memang bisa
gagal di empat tempat berbeda:

**Kalau gagal di penyaring** — nama institusinya tidak ada di
`data/targets.yaml`, atau bentuk penyaruannya tidak tertangkap ketiga jalur
(token, jarak edit, varian confusable). Contoh yang pasti lolos: penyaruan
murni semantik tanpa kemiripan leksikal sama sekali, seperti
`layanan-nasabah-digital.net` — tidak ada satu pun nama merek di situ.
Domain seperti itu hanya bisa ditangkap Penilai C.

**Kalau gagal di Penilai A** — sinyalnya memang tidak menyala. Domain di
Bagian 2 hanya mendapat 60 karena akhiran `.biz.id` justru **sah** untuk
Indonesia, jadi sinyal TLD tidak lazim tidak menyala.

**Kalau gagal di Penilai B** — ini kegagalan paling sistematis, dan sudah
saya ukur. Untuk domain di Bagian 2, Penilai B memberi 30 dan menebak
institusi yang **salah** (BPJS Kesehatan, bukan Indosat), karena kata paling
bermakna semantik di situ adalah `mobile`, bukan nama merek `bima`. Nama
merek justru kata yang paling tidak punya makna semantik.

**Kalau gagal karena waktu** — sertifikat yang terbit sebelum sistem
dinyalakan tidak akan pernah terlihat, karena kami mulai membaca dari ekor
log, bukan dari awal.

---

### 4. "Kenapa Certificate Transparency, bukan sumber lain?"

Karena **penyerang tidak bisa menghindarinya**. Peramban modern menolak
sertifikat HTTPS yang tidak tercatat di log CT publik. Situs phishing butuh
HTTPS agar terlihat meyakinkan — gembok di bilah alamat adalah bagian dari
penipuannya. Jadi mendaftarkan sertifikat adalah langkah wajib, dan
pendaftaran itu publik.

Bandingkan dengan daftar hitam: sifatnya reaktif. Domain masuk daftar setelah
ada korban melapor. CT memberi sinyal pada saat penyerang **bersiap**, bukan
setelah menyerang.

---

### 5. "Kenapa static-ct-api dan bukan RFC 6962?"

RFC 6962 adalah arsitektur CT generasi pertama, berbasis API dinamis
(`get-entries`, `get-sth`). Log jenis itu mahal dioperasikan dan sedang
dipensiunkan.

static-ct-api menyajikan log sebagai **berkas statis** yang bisa diletakkan
di CDN mana pun. Jauh lebih murah, dan operator besar sudah pindah ke sana.
Per Juli 2026 daftar log resmi memuat 16 log arsitektur baru berstatus dapat
dipakai, termasuk milik Let's Encrypt (Sycamore, Willow), IPng Networks
(Gouda, Halloumi), Geomys (Tuscolo), dan TrustAsia.

Kalau saya membangun di atas RFC 6962, sistemnya sudah usang sebelum skripsi
selesai.

---

### 6. ⚠ "Apa yang terjadi kalau log CT-nya mati?"

Ada empat lapis penanganan, dan saya bisa tunjukkan kodenya.

**Kegagalan satu log tidak menghentikan log lain.** Tiap log punya task
sendiri dengan penanganan galat sendiri.

**Jeda mundur bertambah.** Log yang gagal dikunjungi makin jarang, sampai
batas 15 menit.

**Penolakan laju dihormati.** Kalau log membalas 429 (Too Many Requests),
sistem membaca header `Retry-After`, menunggu selama itu, dan **menurunkan
laju dasar** ke host tersebut. Tingkat penaltinya disimpan ke basis data,
jadi bertahan meski proses direstart. Laju pulih perlahan setelah 50
permintaan berturut-turut berhasil.

**Posisi baca tersimpan.** Kalau log mati permanen, entri yang sudah dibaca
tetap ada. Kalau hidup lagi, sistem melanjutkan dari posisi terakhir.

Yang **tidak** bisa dipulihkan: entri yang terbit selama log mati dan
kemudian dipangkas. Itu kehilangan permanen — dan alasan kenapa memantau 16
log sekaligus, bukan satu.

Ada satu kasus khusus yang sempat menjadi bug serius: **404 pada ubin
terakhir**. Awalnya sistem memperlakukannya sama seperti ubin rusak dan
melewatinya, sehingga sampai 256 entri terbaru hilang permanen. Padahal
spesifikasi mewajibkan log menyajikan ubin parsial untuk setiap ukuran pohon
yang sudah di-checkpoint — 404 di ekor hampir selalu berarti "belum tersebar
ke CDN", bukan "rusak". Sekarang posisi **tidak** dimajukan untuk 404;
dicoba lagi, dan baru dilewati setelah 10 kegagalan beruntun.

---

### 7. "Bagaimana kamu memastikan sistem ini tidak melanggar etika penelitian?"

Batas etika bagian 11 **ditegakkan di kode**, bukan sekadar dicatat di
dokumen. Seluruh lalu lintas pengamatan wajib lewat `src/ethics.py`, yang:

- **Menolak metode selain GET.** Melempar `EthicsViolation` di lapisan
  transport.
- **Menolak GET yang membawa badan.** Ini penting: `GET` dengan `data={...}`
  adalah pengiriman formulir dalam segala hal kecuali namanya, dan banyak
  server memprosesnya. Memeriksa verb saja tidak cukup.
- **Menolak tujuan jaringan privat** — loopback, RFC 1918, link-local, CGNAT
  — diperiksa pada alamat literal, hasil DNS, dan **setiap lompatan
  redirect**.
- **Gagal tertutup.** Kalau resolusi DNS gagal sehingga tujuan tidak bisa
  dibuktikan publik, permintaan **ditolak**, bukan diteruskan.
- **Membatasi laju** per host.

Di lapisan peramban, Playwright dijalankan dengan konteks sekali pakai,
pencegat rute yang membatalkan permintaan bukan-GET, dan Service Worker
diblokir (permintaan dari Service Worker tidak melewati pencegat rute).

Ada 30+ uji otomatis khusus untuk ini (`test_ethics.py`,
`test_ratelimit.py`, `test_verify.py`).

**Satu pengecualian yang saya buat sadar:** `src/llm/adapters/` memanggil
model bahasa lewat HTTP biasa, karena butuh POST dan sering menuju
`localhost`. Batas bagian 11 mengatur **pengamatan terhadap situs yang
diteliti**, bukan pemanggilan alat analisis sendiri. Pemisahan ini
didokumentasikan di docstring modulnya.

---

### 8. "Kenapa hasilnya berbeda kalau saya jalankan ulang?"

Tiga sumber variasi, dengan penanganan berbeda:

**Penilai A: sepenuhnya deterministik.** Input sama → output sama, selalu.

**Penilai B: deterministik.** Model embedding tidak punya keacakan saat
inferensi. Yang bisa berbeda hanya kalau model atau kalibrasinya diganti —
dan keduanya tercatat di `model_id` dan `details_json`.

**Penilai C: tidak sepenuhnya deterministik.** `temperature=0` dan `seed=42`
sudah diset, tetapi model bahasa tetap bisa sedikit bervariasi (urutan
operasi floating point, versi runtime). Karena itu:

- Setiap baris skor menyimpan `provider`, `model_id`, `prompt_version`.
- Cache berkunci gabungan keempatnya, sehingga selama identitas tidak
  berubah, hasilnya diambil dari cache dan konsisten.
- Uji regresi (`pytest -m llm`) memeriksa **kelas keputusan**, bukan angka
  persis: `tokopedia.com` harus ≤10, domain penyaru harus ≥41.

**Data CT sendiri berubah** — log terus bertambah. Karena itu setiap kandidat
menyimpan `first_seen_at` dan `entry_index`, sehingga himpunan data pada satu
titik waktu bisa direkonstruksi.

---

### 9. ⚠ "Angka keunggulan waktumu bisa dipercaya tidak?"

Sebagian, dan saya bisa memisahkan mana yang bisa mana yang tidak.

Dari empat sumber daftar hitam, **hanya PhishTank yang memberi tahu kapan
sebuah URL dilaporkan** (`submission_time`). Untuk sumber itu, keunggulan
waktu **eksak**.

Tiga sumber lain (OpenPhish, URLhaus, Google Safe Browsing) hanya memberi
tahu bahwa domain ada di daftar **sekarang**. Yang saya tahu hanyalah kapan
saya **mendeteksi** kemunculannya. Karena poll dijalankan harian, angka dari
ketiganya adalah **batas atas** yang bisa melebih-lebihkan sampai 24 jam.

Ini tidak disembunyikan: kolom `ketepatan` di `keunggulan-waktu.csv` menandai
tiap baris sebagai `eksak` atau `batas_atas`, dan `first_listed_at` hanya
diisi kalau sumbernya benar-benar memberi tahu. Untuk Bab IV saya melaporkan
keduanya terpisah, dengan sebaran (median dan kuartil), bukan satu angka
rata-rata.

Kalau ingin angka yang lebih ketat, poll harus lebih sering — dengan harga
membebani layanan publik gratis, yang bertentangan dengan batas etika bagian
11.

---

### 10. "Kenapa hanya 55 institusi? Kenapa tidak semua?"

`data/targets.yaml` memuat 55 institusi dalam enam kategori: perbankan,
dompet digital, instansi pemerintah, perguruan tinggi, lokapasar, dan
telekomunikasi.

Jumlahnya sesuai rentang yang ditetapkan spesifikasi (50-100), dan dipilih
berdasarkan dua kriteria: institusi yang **paling sering menjadi sasaran
phishing di Indonesia**, dan yang punya basis pengguna besar sehingga
dampaknya nyata.

Menambah institusi tidak gratis. Setiap alias baru menambah positif palsu —
alias pendek dan umum paling parah. Contoh nyata dari data saya: alias `blu`
(BCA Digital) menangkap ratusan host internal Microsoft Azure yang kebetulan
memuat rangkaian huruf itu. Alias `tri` (Indosat) menangkap domain berbahasa
Inggris yang memuat "tri-".

Daftar ini adalah artefak penelitian yang terversi, dan penambahannya harus
dicatat karena mengubah himpunan kandidat.

---

### 11. ⚠ "Model bahasanya cuma 4 miliar parameter. Apa itu cukup?"

Tidak cukup untuk mengklaim "inilah kemampuan model bahasa". Cukup untuk
menjawab pertanyaan penelitian yang saya ajukan.

Yang saya bandingkan adalah **tiga pendekatan**, bukan tiga model terbaik di
kelasnya. Qwen3-4B kuantisasi Q4 dipilih karena bisa berjalan di laptop tanpa
GPU, sehingga eksperimennya dapat direplikasi tanpa infrastruktur khusus.

Yang penting: **arsitekturnya dibuat agar model bisa ditukar tanpa menyentuh
kode.** Mengubah tiga baris di `.env` (`LLM_BASE_URL`, `LLM_API_KEY`,
`LLM_MODEL`) cukup untuk berpindah ke server kampus atau penyedia daring.
Perintah `python -m src.llm.rescore --model <lain>` menilai ulang kandidat
yang sudah ada dan menyimpan hasilnya **berdampingan** — jadi perbandingan
antar-model tersedia tanpa mengulang pengumpulan data.

Kalau penguji ingin melihat hasil dengan model yang lebih besar, itu satu
perintah, bukan pekerjaan ulang.

**Dan hasilnya sudah cukup menarik apa adanya:** untuk domain di Bagian 2,
model 4B ini memberi skor 71 dengan alasan yang tepat, sementara Penilai B
memberi 30 dan salah menebak institusi.

---

### 12. "Kenapa Penilai C jauh lebih lambat? Apa itu masalah?"

Median waktu proses per kandidat:

| Penilai | Median | Relatif terhadap A |
|---|---|---|
| A (aturan) | 38 µs | 1× |
| B (embedding) | 1,6 ms | ±42× |
| C (model bahasa) | 10.515 ms | ±277.000× |

Ini **temuan**, bukan masalah. Salah satu keluaran yang wajib diukur menurut
spesifikasi bagian 10 adalah "waktu proses dan penggunaan sumber daya penilai
C, per model".

Implikasi praktisnya nyata: dengan 10,5 detik per kandidat, menilai 2.600
kandidat butuh 7-8 jam. Untuk sistem produksi yang harus memproses jutaan
sertifikat per hari, Penilai C tidak dapat dipakai sendirian. Yang masuk akal
adalah **penyaringan bertingkat**: Penilai A menyaring cepat dan murah,
Penilai C hanya menilai yang lolos.

Perlu dicatat, semua angka ini dari CPU tanpa GPU. Di server kampus dengan
GPU, angkanya akan jauh berbeda — dan karena setiap baris skor menyimpan
penanda waktu dan identitas model, pengukuran bisa disaring per rentang waktu
dan dibandingkan antar-lingkungan.

---

### 13. "Apa yang terjadi kalau model bahasanya mengeluarkan JSON rusak?"

Model lokal sering menghasilkan JSON tidak sempurna. Penanganannya berlapis:

**Pembersihan.** `schema.py` membuang blok `<think>` (termasuk yang tidak
punya penutup), pagar kode ` ```json `, dan kalimat pengantar seperti "Tentu!
Berikut hasilnya:". Ekstraksi array JSON dilakukan dengan penghitungan kurung
yang seimbang, sehingga tanda kurung di dalam string tidak mengacaukannya.

**Validasi.** Hasilnya divalidasi `pydantic`: skor harus bilangan bulat 0-100,
domain harus ada.

**Percobaan ulang dengan instruksi lebih tegas.** Kalau validasi gagal,
prompt diulang dengan tambahan: "PERINGATAN: balasan sebelumnya tidak dapat
diurai. Karakter pertama balasanmu harus '[' dan karakter terakhir harus
']'." Diulang sampai `LLM_MAX_RETRIES`.

**Menyerah dengan aman.** Kalau tetap gagal, kandidat ditandai
`belum_dinilai` dan **pipa data tetap berjalan**. Baris yang gagal tidak
masuk cache (agar percobaan berikutnya tidak mewarisi kegagalan sementara),
tidak masuk metrik, dan tidak masuk statistik latensi — latensi panggilan
yang gagal bukan ukuran waktu proses penilaian.

Ada 22 uji khusus untuk skenario ini di `test_llm.py`.

---

### 14. ⚠ "Kamu bilang prompt-nya pernah salah. Ceritakan."

Ini kesalahan yang saya temukan lewat uji manual, dan saya anggap salah satu
pelajaran metodologis terpenting dari penelitian ini.

Prompt versi pertama menanyakan sesuatu yang **ambigu**. Model menjawab
pertanyaan "apakah domain ini berkaitan dengan institusi Indonesia?" padahal
yang saya maksud "apakah domain ini **menyaru** institusi Indonesia?".

Akibatnya `tokopedia.com` — domain resmi Tokopedia — mendapat skor **90**.
Dari sudut pandang model, jawabannya benar: itu memang sangat berkaitan
dengan institusi Indonesia. Yang salah pertanyaannya.

Perbaikannya: prompt v1 mendefinisikan arti setiap rentang skor secara
eksplisit, dan menyatakan tegas bahwa domain resmi bernilai 0. Setelah itu
`tokopedia.com` turun menjadi 0.

**Yang saya lakukan agar tidak terulang:**

1. Prompt disimpan di berkas terpisah dan **diberi versi**. Setiap perubahan
   isi wajib menaikkan versi, karena `prompt_version` ikut menjadi kunci
   cache dan kunci identitas baris skor. Mengubah v1 di tempat akan membuat
   hasil lama tidak dapat direplikasi.
2. Empat kasus dari uji manual saya dijadikan **uji regresi otomatis terhadap
   model sungguhan** (`pytest -m llm`). Uji itu gagal kalau `tokopedia.com`
   mendapat skor di atas 10.

Pelajarannya: pada penilai berbasis model bahasa, **prompt adalah bagian dari
metodologi, bukan detail implementasi.** Ia harus diperlakukan seperti
instrumen ukur — diberi versi, diuji, dan dilaporkan.

---

### 15. ⚠ "Apa keterbatasan terbesar penelitian ini?"

Saya sebutkan lima, urut dari yang paling serius.

**Pertama, kebenaran acuannya lemah.** Sebagian besar kandidat tidak pernah
muncul di daftar hitam mana pun, sehingga bergantung pada pelabelan manual
saya sendiri — subjektif dan terbatas jumlahnya. Kandidat yang belum
berlabel dihitung sebagai negatif, dan asumsi itu menaikkan presisi secara
semu. Ditandai eksplisit di kolom `basis_label`.

**Kedua, periodenya pendek.** Data CT tidak bisa diambil surut, jadi
himpunan datanya terbatas pada rentang sejak sistem dinyalakan. Domain
phishing yang terbit sebelum itu tidak akan pernah terlihat.

**Ketiga, satu model bahasa, satu mesin.** Angka latensi Penilai C khusus
untuk Qwen3-4B Q4 di CPU laptop ini. Tidak dapat digeneralisasi ke model
lain atau perangkat keras lain. Arsitekturnya memungkinkan penilaian ulang,
tetapi dalam skripsi ini baru satu model yang diukur menyeluruh.

**Keempat, daftar target menentukan batas atas recall.** Sistem hanya bisa
menemukan penyaruan terhadap 55 institusi yang saya daftarkan. Penyaruan
terhadap institusi di luar daftar tidak akan pernah masuk kandidat — dan
karena tidak masuk kandidat, saya bahkan tidak tahu berapa banyak yang
terlewat. Ini keterbatasan yang **tidak bisa saya ukur dari dalam sistem**.

**Kelima, tidak ada verifikasi bahwa kandidat benar-benar menipu korban.**
Sistem mengamati nama domain dan tampilan halaman. Apakah ada korban yang
benar-benar tertipu, di luar jangkauan pengamatan pasif.

---

# Bagian 6 — Ketika ada yang rusak

## 6.1 Ingest berhenti sendiri

**Gejala:** proses mati tanpa pesan jelas, atau berhenti menghasilkan
kandidat baru.

**Penyebab paling mungkin, urut kemungkinan:**

**(a) Prosesnya memang tidak dijalankan lagi.** Kalau dijalankan dari
terminal, menutup terminal mematikan prosesnya. Solusinya daftarkan ke Task
Scheduler:

```bash
powershell -ExecutionPolicy Bypass -File .\scripts\register_ingest_task.ps1 -StartNow
```

**(b) Komputer restart.** Task Scheduler menyalakannya lagi saat login.
Periksa:

```bash
Get-ScheduledTask -TaskName 'CT-Phishing-Monitor-Ingest'
```

**(c) Galat waktu dan zona.** Ini pernah menjadi bug serius. SQLite tidak
menyimpan offset zona waktu, sehingga waktu yang dibaca kembali bersifat
*naive*; mengurangkannya dengan waktu sadar-zona melempar `TypeError` dan
mematikan **seluruh** proses. Sudah diperbaiki (`src/db.py:as_utc`), dan ada
uji regresinya. Kalau melihat `TypeError: can't subtract offset-naive and
offset-aware datetimes` di log, berarti ada pembacaan kolom waktu baru yang
lupa melewati `as_utc`.

**Cara memeriksa:**

```bash
Get-Content data\logs\ingest-<tanggal>.log -Tail 50
python -m src.ingest.stats
```

Kalau `updated_at` tiap log jauh tertinggal, ingest memang tidak jalan.

## 6.2 Basis data terkunci

**Gejala:** `sqlite3.OperationalError: database is locked`

**Penyebab:** proses lain sedang menulis lama, atau ada proses yang macet
memegang transaksi.

**Perbaikan:**

WAL dan `busy_timeout=30000` sudah aktif, jadi ini seharusnya jarang. Kalau
tetap terjadi:

1. Lihat proses Python yang berjalan:
   ```bash
   Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Select-Object ProcessId, CommandLine
   ```
2. Hentikan yang macet: `Stop-Process -Id <id>`
3. Kalau ada berkas `-wal` besar tertinggal, gabungkan:
   ```bash
   python -c "import sqlite3; c=sqlite3.connect('data/ct.sqlite3'); c.execute('PRAGMA wal_checkpoint(TRUNCATE)'); c.close()"
   ```

**Jangan** menghapus berkas `.sqlite3-wal` atau `.sqlite3-shm` secara manual
saat ada proses berjalan — itu bisa merusak basis data.

## 6.3 Log membalas 429 terus-menerus

**Gejala:** di log muncul berulang:

```
WARNING [Geomys 'Tuscolo2026h2'] menolak laju; tingkat penalti 4, jeda 480 detik
```

**Penyebab:** kita meminta terlalu sering, atau operator sedang membatasi
lalu lintas secara umum.

**Ini sebagian besar normal dan sudah ditangani sendiri.** Sistem menurunkan
laju ke host tersebut dan memperjarang kunjungan. Tingkat penaltinya tersimpan
di basis data, jadi bertahan meski proses direstart.

**Kalau berlanjut berhari-hari**, turunkan laju dasar di `.env`:

```bash
RATE_LIMIT_RPS=1
INGEST_MAX_TILES_PER_CYCLE=16
INGEST_POLL_SECONDS=60
```

**Ini soal etika, bukan sekadar teknis.** Log CT dijalankan sukarela oleh
operator seperti Let's Encrypt dan IPng Networks. Membebani layanan publik
gratis tidak bisa dipertahankan di Bab 1 yang mengklaim pengamatan yang
bertanggung jawab. Kalau ragu, pelankan.

Memeriksa tingkat penalti tersimpan:

```bash
python -c "import sqlite3; c=sqlite3.connect('data/ct.sqlite3'); [print(r) for r in c.execute('select description, throttle_level, cooldown_until from log_positions where throttle_level>0')]"
```

## 6.4 Ollama tidak merespons

**Gejala:**

```
GAGAL — penyedia tidak merespons. Periksa alamat, kunci, dan nama model.
```

**Langkah pemeriksaan, urut:**

1. **Apakah Ollama hidup?**
   ```bash
   Get-Process ollama
   Invoke-WebRequest http://localhost:11434/api/tags -UseBasicParsing
   ```
   Kalau mati, jalankan aplikasi Ollama.

2. **Apakah modelnya ada?**
   ```bash
   ollama list
   ```
   Harus ada `qwen3-nothink:latest`. Kalau hilang, buat ulang dari Modelfile
   yang ada di akar proyek:
   ```bash
   ollama create qwen3-nothink -f Modelfile
   ```

3. **Apakah `.env` benar?**
   ```bash
   python -m src.llm.health
   ```
   Perhatikan `LLM_BASE_URL` harus berakhiran `/v1`.

## 6.5 Tangkapan layar kosong atau tidak dihasilkan

**Gejala:** kolom `screenshot_path` kosong, atau berkas PNG-nya kosong/hitam.

**Penyebab dan perbaikan:**

**(a) Peramban belum dipasang.**
```bash
python -m playwright install chromium
```

**(b) Situsnya memang mati.** Ini penyebab paling umum dan **bukan bug** —
domain phishing berumur pendek. Periksa kolom `error` dan `http_status`:

```bash
python -c "import sqlite3; c=sqlite3.connect('data/ct.sqlite3'); [print(r) for r in c.execute('select d.domain, v.http_status, v.error from verifications v join domains d on d.id=v.domain_id where v.screenshot_path is null limit 10')]"
```

Kalau `dns_resolves = 0`, domainnya sudah tidak ada.

**(c) Penjaga etika memblokir navigasinya.** Ini pernah menjadi bug: fungsi
pemeriksa alamat privat mengembalikan `True` untuk apa pun yang bukan alamat
IP, sehingga **semua** navigasi diblokir dan setiap tangkapan layar gagal
dengan `net::ERR_FAILED`. Sudah diperbaiki dan ada uji regresinya. Kalau
melihat `ERR_FAILED` pada **semua** domain sekaligus, curigai penjaga rute
di `src/verify/passive.py`.

**(d) Situsnya di balik proteksi bot.** Cloudflare dan sejenisnya sering
membalas 403. Ini terekam apa adanya sebagai data — bukan kegagalan sistem.

## 6.6 Penilai C timeout

**Gejala:**

```
panggilan gagal (percobaan 3/3): ReadTimeout:
menyerah setelah 3 percobaan — 20 domain ditandai belum_dinilai
Selesai: 0 dinilai, 0 dari cache, 120 belum_dinilai.
```

**Penyebab hampir pasti: pengaturan terlalu agresif untuk model di CPU.**
Ini pernah terjadi dan penyebabnya persis itu — `.env` masih memuat nilai
bawaan lama.

**Perbaikan.** Pastikan `.env` berisi:

```bash
LLM_TIMEOUT_S=300
LLM_BATCH_SIZE=8
LLM_MAX_CONCURRENCY=2
```

Penjelasannya: model 4B di CPU butuh belasan detik untuk menghasilkan JSON
berisi delapan objek. Dengan `LLM_TIMEOUT_S=60`, permintaan diputus sebelum
model selesai. Dan `LLM_MAX_CONCURRENCY=4` membuat empat permintaan berebut
CPU yang sama, sehingga semuanya melambat dan semuanya kehabisan waktu.

Kalau masih timeout, perkecil lagi kelompoknya (`LLM_BATCH_SIZE=4`) — makin
sedikit domain per panggilan, makin pendek keluaran yang harus dihasilkan.

**Kabar baiknya:** domain yang gagal ditandai `belum_dinilai` dan akan
**dicoba lagi otomatis** pada eksekusi berikutnya. Tidak ada yang hilang,
cukup jalankan ulang setelah memperbaiki pengaturan.

## 6.7 Dasbor tidak bisa dibuka

**Gejala:** peramban menampilkan "tidak dapat terhubung", atau semua halaman
membalas `500 Internal Server Error`.

**(a) Servernya tidak jalan.** Jalankan di terminal terpisah dan biarkan
terbuka:
```bash
python -m src.api.app
```

**(b) Porta 8000 dipakai proses lain.**
```bash
Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue
```
Ubah porta di `.env`: `DASHBOARD_PORT=8001`

**(c) Semua halaman 500.** Lihat traceback di terminal tempat server jalan.
Penyebab yang pernah terjadi: versi Starlette baru mengubah tanda tangan
`TemplateResponse`, sehingga bentuk lama membuat **setiap** halaman gagal.
Sudah diperbaiki, dan ada uji (`test_api.py`) yang menangkapnya. Kalau muncul
lagi setelah memperbarui pustaka, jalankan `pytest tests/test_api.py` — uji
itu akan menunjuk masalahnya.

**(d) Tangkapan layar tidak muncul di halaman detail.** Berkasnya mungkin
sudah dipindah atau dihapus. Kolom `screenshot_path` menyimpan path relatif
terhadap akar proyek, jadi dasbor harus dijalankan dari akar proyek.

---

# Bagian 7 — Istilah teknis

Disusun agar bisa langsung dipakai di Bab II dan saat menjawab penguji.

## Certificate Transparency

**Certificate Transparency (CT)** — sistem pencatatan publik untuk sertifikat
HTTPS. Setiap sertifikat harus tercatat di log publik sebelum peramban mau
memercayainya. Tujuan aslinya mendeteksi otoritas sertifikat yang nakal;
efek sampingnya, setiap domain yang meminta HTTPS jadi terlihat publik —
dan itulah yang dimanfaatkan penelitian ini.

**Log CT** — server yang menyimpan catatan sertifikat dalam urutan yang tidak
bisa diubah, memakai struktur pohon Merkle. Dijalankan operator seperti
Google, Let's Encrypt, Cloudflare, dan IPng Networks.

**RFC 6962** — spesifikasi CT generasi pertama, berbasis API dinamis. Sedang
dipensiunkan karena mahal dioperasikan.

**static-ct-api** — arsitektur CT generasi baru (spesifikasi C2SP). Log
disajikan sebagai **berkas statis** yang bisa diletakkan di CDN mana pun,
jauh lebih murah. Inilah arsitektur yang dipakai sistemmu.

**C2SP** — *Community Cryptography Specification Project*, tempat
spesifikasi static-ct-api dan tlog-tiles diterbitkan.

**Checkpoint** — berkas kecil di setiap log yang menyatakan "saat ini saya
berisi N entri, dan hash akar pohonnya X". Ini yang dibaca sistem untuk tahu
ada entri baru. Isinya empat baris: nama log, jumlah entri, hash akar
(base64), lalu tanda tangan.

**Ubin (tile)** — potongan log berisi tepat **256 entri**. Alamatnya disusun
bertingkat (`x002/x996/678`) supaya operator bisa menyimpan jutaan ubin
sebagai berkas biasa tanpa satu direktori berisi jutaan berkas.

**Ubin parsial** — ubin terakhir yang belum penuh, dialamatkan dengan akhiran
`.p/<jumlah>`. Misalnya `.p/143` berarti ubin itu baru berisi 143 dari 256
entri.

**Entry bundle** — nama lain untuk ubin data: berkas biner berisi 256 entri
berurutan.

**TileLeaf** — struktur biner satu entri di dalam ubin data. Isinya: waktu
(8 byte), jenis entri (2 byte), sertifikat, ekstensi, dan daftar sidik jari
rantai penerbit.

**Precertificate** — sertifikat "pra-terbit" yang dikirim ke log sebelum
sertifikat asli diterbitkan. Penting untuk diketahui: di dalam entri precert
ada **dua** hal berbeda — `TBSCertificate` (bukan sertifikat lengkap, tidak
bisa diurai pustaka X.509) dan `pre_certificate` (sertifikat utuh, inilah
yang diurai sistemmu).

**Pohon Merkle** — struktur pohon hash yang membuat log tidak bisa diubah
diam-diam. Setiap perubahan pada entri lama akan mengubah hash akar.

**Indeks entri (entry index)** — nomor urut sebuah entri di dalam log,
dimulai dari 0. Nomor ubinnya = indeks ÷ 256.

**Lag** — berapa entri yang belum terbaca sistem, yaitu ukuran pohon dikurangi
posisi baca terakhir.

## Sertifikat

**X.509** — format standar sertifikat digital.

**DER** — pengodean biner sertifikat X.509. Inilah bentuk yang tersimpan di
log CT.

**CN (Common Name)** — kolom nama di bagian subject sertifikat. Cara lama
menuliskan nama domain, hanya bisa satu.

**SAN (Subject Alternative Name)** — ekstensi standar yang memuat daftar nama
domain sebuah sertifikat, bisa puluhan sekaligus. Ini sumber utama nama
domain bagi sistemmu.

**not_before / not_after** — awal dan akhir masa berlaku sertifikat.

**Penerbit (issuer)** — otoritas yang menerbitkan sertifikat, misalnya Let's
Encrypt.

**Wildcard** — sertifikat untuk `*.contoh.com` yang berlaku untuk semua
subdomain. Sistemmu menormalkannya menjadi `contoh.com`.

## Nama domain

**TLD (Top-Level Domain)** — akhiran paling kanan: `.com`, `.id`, `.top`.

**Public Suffix List** — daftar akhiran yang di bawahnya publik boleh
mendaftar. Dibutuhkan karena `.co.id` adalah akhiran, bukan domain milik
seseorang. Sistemmu memakai salinan offline agar deterministik dan tidak
menghasilkan lalu lintas jaringan tersembunyi.

**Domain terdaftar (registrable domain)** — bagian yang benar-benar dibeli
seseorang. Untuk `aktivasi-ulang-bima-mobile.web-pusat-id.biz.id`, yang
terdaftar adalah `web-pusat-id.biz.id`.

**SLD (Second-Level Domain)** — label tepat sebelum akhiran. Pada
`bri.co.id`, SLD-nya `bri`.

**Subdomain** — bagian di kiri domain terdaftar. Pemiliknya bisa membuat
sebanyak apa pun tanpa mendaftar ulang — inilah kenapa "merek di subdomain"
adalah sinyal terkuat Penilai A.

**Punycode / A-label** — cara menuliskan nama domain berhuruf non-Latin dalam
ASCII, berawalan `xn--`. Contoh: `bri.co.id` dengan huruf Kiril menjadi
`xn--br-8cd.co.id`.

> **Jebakan yang perlu kamu tahu:** ekor A-label adalah base36 yang **sering
> memuat rangkaian huruf yang mirip nama merek secara kebetulan**.
> `xn--aerft-koc2588bca.ph` sebenarnya `aeroflot.ph` — sama sekali bukan
> penyaruan BCA, tetapi memuat huruf `bca`. Karena itu sistemmu **selalu
> mendekode punycode dulu** sebelum mencocokkan token, baik di penyaring
> maupun di Penilai A.

**Homoglyph** — karakter yang bentuknya mirip tetapi berbeda kode. Contoh
klasik: `а` Kiril mirip `a` Latin, `і` Kiril mirip `i` Latin. Dipakai
menyaru: `bri.co.id` dengan `і` Kiril terlihat identik tetapi domainnya lain.

**Typosquatting** — mendaftarkan domain yang berjarak satu-dua salah ketik
dari domain asli: `tokopedla.com`, `brl.co.id`.

**Confusable** — pasangan karakter yang lazim dipertukarkan penyaru:
`i`↔`l`↔`1`, `o`↔`0`, `rn`↔`m`, `w`↔`vv`.

**UUID** — pengenal acak berpola `8-4-4-4-12` heksadesimal. Banyak muncul di
nama host layanan awan, dan kebetulan sering memuat rangkaian huruf yang
mirip merek.

## Pengukuran dan pencocokan

**Jarak edit (Levenshtein)** — jumlah minimum penyisipan, penghapusan, atau
penggantian karakter untuk mengubah satu kata menjadi kata lain.
`tokopedla` → `tokopedia` berjarak 1.

**Damerau-Levenshtein** — sama, tetapi **transposisi dua huruf bersebelahan
dihitung satu operasi**. `sscasn` → `sscsan` berjarak 1, bukan 2. Dipakai
karena transposisi adalah pola salah ketik yang sangat lazim. Inilah varian
yang dipakai sistemmu.

**Embedding** — representasi teks sebagai vektor angka, di mana teks yang
maknanya mirip menghasilkan vektor yang berdekatan.

**Kemiripan kosinus** — ukuran kedekatan dua vektor: kosinus sudut di
antaranya. Nilainya −1 sampai 1; makin mendekati 1 makin mirip. Karena vektor
sudah dinormalkan panjangnya, perhitungannya cukup perkalian titik.

**Kalibrasi normalisasi** — proses menentukan rentang kerja `(lantai,
langit)` sebuah model sebelum kemiripan mentah diubah menjadi skor 0-100.
Wajib dilakukan per model karena rentang tiap model berbeda jauh: MiniLM
menyebar di 0,28-1,00, e5-large hanya di 0,79-0,92.

**Penjenuhan (saturation)** — kondisi ketika terlalu banyak nilai menumpuk di
batas skala (misalnya ratusan kandidat bernilai persis 100), sehingga urutan
peringkat menjadi seri dan informasi hilang. Inilah yang dicegah kalibrasi.

## Metrik evaluasi

**Positif benar (TP)** — phishing yang ditandai phishing.
**Positif palsu (FP)** — bukan phishing tetapi ditandai phishing (alarm palsu).
**Negatif palsu (FN)** — phishing tetapi tidak ditandai (terlewat).
**Negatif benar (TN)** — bukan phishing dan tidak ditandai.

**Presisi** = TP / (TP + FP). Dari yang ditandai, berapa persen benar.

**Recall** = TP / (TP + FN). Dari seluruh phishing, berapa persen tertangkap.

**F1** = rata-rata harmonik presisi dan recall. Rata-rata harmonik dipakai
supaya nilai yang timpang tidak tertutupi — kalau salah satunya nol, F1 nol.

**Akurasi** = (TP + TN) / total. **Tidak dipakai** di penelitian ini. Dengan
ketimpangan kelas ekstrem, sistem yang selalu menjawab "bukan" mendapat
akurasi 98% tanpa mendeteksi apa pun.

**Ketimpangan kelas (class imbalance)** — kondisi ketika satu kelas jauh
lebih banyak daripada yang lain. Di sini, kandidat yang bukan phishing jauh
lebih banyak daripada yang phishing.

**Kurva presisi-recall** — grafik yang menunjukkan pertukaran antara presisi
dan recall pada berbagai ambang. Lebih informatif daripada satu angka.

**Ambang (threshold)** — batas skor untuk menyatakan "ini phishing". Menaikkan
ambang menaikkan presisi tetapi menurunkan recall.

**Kappa Cohen** — ukuran kesepakatan antara dua penilai yang
**memperhitungkan kesepakatan kebetulan**. Penting justru karena kelas
positifnya jarang: dua penilai yang sama-sama menebak "bukan" akan terlihat
sangat sepakat padahal tidak berarti apa-apa.

**Median vs rata-rata** — median adalah nilai tengah, tidak terpengaruh
pencilan. Untuk waktu proses selalu dipakai median, karena satu panggilan
yang tertahan lama akan mengangkat rata-rata secara menyesatkan.

**Persentil** — p95 berarti 95% pengukuran berada di bawah nilai itu. Dipakai
untuk melihat kasus terburuk yang wajar.

**Keunggulan waktu (lead time)** — selisih jam antara saat sistem melihat
domain di CT dan saat domain itu muncul di daftar hitam. Positif berarti
sistem lebih dulu.

## Basis data dan sistem

**SQLite** — basis data berbentuk satu berkas, tanpa server.

**WAL (Write-Ahead Logging)** — mode SQLite di mana perubahan ditulis ke
berkas log terpisah lebih dulu. Efeknya pembaca dan penulis bisa berjalan
bersamaan tanpa saling memblokir.

**Busy timeout** — berapa lama SQLite menunggu ketika basis data sedang
dikunci sebelum menyerah. Diset 30 detik; tanpa ini, perintah pemeriksa
statistik gagal seketika saat ingest sedang menulis.

**Naive vs aware datetime** — waktu *naive* tidak menyimpan informasi zona
waktu, *aware* menyimpannya. SQLite mengembalikan naive meski disimpan
sebagai aware. Mengurangkan keduanya melempar `TypeError` — pernah mematikan
seluruh proses ingest. Semua pembacaan kolom waktu sekarang lewat
`src/db.py:as_utc`.

**Migrasi skema** — mengubah struktur tabel tanpa merusak data yang sudah ada.

**Idempoten** — sifat operasi yang aman dijalankan berkali-kali dengan hasil
sama.

## Jaringan dan etika

**Jeda mundur eksponensial (exponential backoff)** — strategi mencoba ulang
di mana jeda berlipat ganda setiap kegagalan (30 detik, 60, 120, ...) sampai
batas atas. Mencegah sistem yang gagal terus-menerus membanjiri layanan yang
sedang bermasalah.

**Retry-After** — header HTTP yang dikirim server bersama balasan 429 atau
503, memberi tahu berapa lama klien harus menunggu. Sistemmu menghormatinya,
tetapi membatasinya di 30 menit — sebagian server mengirim nilai berjam-jam
yang akan mengunci pemantauan sampai restart.

**429 Too Many Requests** — balasan server yang berarti "kamu terlalu sering
meminta".

**Token bucket** — algoritma pembatas laju. Ember berisi token yang terisi
ulang dengan laju tetap; setiap permintaan menghabiskan satu token. Kalau
ember kosong, permintaan menunggu.

**Fail closed / fail open** — ketika pemeriksaan keamanan tidak bisa
diselesaikan, *fail closed* berarti menolak (aman), *fail open* berarti
meneruskan (berbahaya). Penjaga etika sistemmu **fail closed**: kalau
resolusi DNS gagal sehingga tujuan tidak terbukti publik, permintaan ditolak.

**RFC 1918** — rentang alamat IP privat (`10.x`, `172.16-31.x`, `192.168.x`)
yang hanya berlaku di jaringan lokal. Ditolak penjaga etika.

**CGNAT** — rentang `100.64.x` yang dipakai penyedia internet secara internal.
Juga ditolak.

**Loopback** — `127.0.0.1` dan `::1`, alamat komputer sendiri.

**Service Worker** — skrip peramban yang bisa mengirim permintaan jaringan
**di luar** pencegat rute biasa. Karena itu diblokir sepenuhnya saat
mengambil tangkapan layar.

## Model bahasa

**LLM (Large Language Model)** — model bahasa besar. Di sini Qwen3-4B
kuantisasi Q4_K_M, dijalankan lokal lewat Ollama.

**Kuantisasi** — memperkecil model dengan menurunkan presisi bobotnya. `Q4`
berarti 4 bit per bobot, membuat model 4 miliar parameter muat di ±2,5 GB
dan bisa berjalan tanpa GPU. Harganya sedikit penurunan kualitas.

**Ollama** — perangkat lunak untuk menjalankan model bahasa secara lokal,
menyediakan antarmuka kompatibel OpenAI di `http://localhost:11434/v1`.

**Antarmuka kompatibel OpenAI** — bentuk API yang menjadi standar de facto.
Karena Ollama, vLLM, LM Studio, Groq, dan sebagian besar server kampus
menyediakannya, satu adaptor cukup untuk semuanya.

**Prompt** — instruksi yang dikirim ke model. Di penelitian ini prompt adalah
**bagian dari metodologi**, bukan detail implementasi: disimpan di berkas
terpisah, diberi versi, dan diuji regresi.

**Versi prompt (prompt_version)** — penanda versi yang ikut menjadi kunci
cache dan kunci identitas baris skor. Mengubah isi prompt tanpa menaikkan
versi akan membuat hasil lama tidak dapat direplikasi.

**Blok `<think>`** — sebagian model menuliskan penalaran internal di dalam
tag ini sebelum menjawab. Varian `qwen3-nothink` tidak melakukannya, tetapi
sistem tetap membuangnya secara defensif karena model kampus nanti bisa
berperilaku lain.

**Temperature** — parameter yang mengatur keacakan keluaran model. Diset 0
untuk hasil sekonsisten mungkin.

**Cache berkunci identitas** — cache yang kuncinya `(penyedia, model, versi
prompt, domain)`, bukan nama domain saja. Ini yang membuat pergantian model
otomatis membatalkan hasil lama — tanpa itu, seluruh perbandingan antar-model
menjadi tidak sah.

**ONNX Runtime** — mesin inferensi model yang tidak membutuhkan PyTorch.
Dipakai lewat `fastembed` karena DLL PyTorch diblokir kebijakan keamanan
Windows di mesin ini.

---

*Dokumen ini menjelaskan keadaan kode per 27 Juli 2026. Kalau kamu mengubah
bobot, ambang, prompt, atau daftar target, perbarui bagian yang relevan —
terutama Bagian 4 dan 5, karena itulah yang akan kamu pertahankan di sidang.*
