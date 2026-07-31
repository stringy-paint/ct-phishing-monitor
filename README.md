# ct-phishing-monitor

Sistem deteksi dini domain phishing penyaru institusi Indonesia berbasis
Certificate Transparency (arsitektur **static-ct-api**, C2SP). Komponen
implementasi skripsi — lihat `spesifikasi-implementasi-final.md`.

**Status: seluruh mesin sistem terpasang** (pipa data, tiga penilai,
verifikasi pasif, pemantau daftar hitam, pelabelan manual, dasbor, ekspor CSV).

---

## Arsitektur

```
log_list v3 (dinamis) -> tiled_logs usable
        |  poll checkpoint, laju adaptif (hormati Retry-After)
        v
[/tile/data/<N>]  ubin data 256 entri, resume dari posisi tersimpan
        |
        v  parser biner TileLeaf -> DER
[cryptography]    ekstrak CN + SAN, dedup
        |
        v
[CandidateFilter] token merek + jarak edit + varian confusable
        |         (tolak label heksa/UUID/acak)
        v
[SQLite WAL]  ------+-------------------+-------------------+
                    v                   v                   v
             [Penilai A]         [Penilai B]         [Penilai C]
            aturan berbobot    embedding semantik   model bahasa
                                                          |
                                                  [Adaptor penyedia]
                                                  lokal / kampus / daring
                    |                   |                   |
                    +-------------------+-------------------+
                                        |  skor disimpan TERPISAH
                                        v
        [Verifikasi pasif] DNS + HTTP GET + tangkapan layar
                                        |
        [Pemantau daftar hitam] OpenPhish, PhishTank, URLhaus, GSB v5
                                        |
        [Dasbor + pelabelan manual + ekspor CSV]
```

---

## Pemasangan

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
copy .env.example .env
python -m src.migrate
```

---

## Perintah

### Pipa data

```bash
python -m src.ingest.run              # berjalan terus
python -m src.ingest.run --once       # satu siklus per log
python -m src.ingest.stats            # posisi per log + kandidat
```

Agar berjalan otomatis tanpa terminal terbuka:

```bash
powershell -ExecutionPolicy Bypass -File .\scripts\register_ingest_task.ps1 -StartNow
```

### Penyaringan ulang

```bash
python -m src.filter.refilter --dry-run   # hitung positif palsu
python -m src.filter.refilter             # tandai (tidak menghapus)
```

### Penilai

```bash
python -m src.scorers.run_rule                 # A — aturan berbobot
python -m src.scorers.run_embedding            # B — embedding semantik
python -m src.scorers.run_llm                  # C — model bahasa
python -m src.scorers.compare_embedding        # bandingkan dua model B
python -m src.scorers.calibrate_embedding      # ukur rentang model B baru
python -m src.scorers.report --top 30 --csv data/exports/penilai-a.csv
```

### Verifikasi & daftar hitam

```bash
python -m src.verify.run --limit 50 --min-score 60
python -m src.verify.run --no-screenshot        # DNS + HTTP saja
python -m src.blacklist.run                     # poll semua sumber
```

### Model bahasa

```bash
python -m src.llm.health                        # cek penyedia
python -m src.llm.rescore --provider openai_compatible --model <nama>
```

### Dasbor & ekspor

```bash
python -m src.api.app        # http://127.0.0.1:8000
python -m src.export         # seluruh CSV bagian 10
pytest                       # uji unit
pytest -m llm                # uji regresi terhadap model sungguhan
```

---

## Batas etika (spesifikasi bagian 11) — ditegakkan di kode

Seluruh lalu lintas HTTP pengamatan wajib melalui `src/ethics.py`:

- **Hanya GET tanpa badan.** Metode lain — dan GET yang membawa
  `data=`/`content=` (pengiriman formulir terselubung) — memunculkan
  `EthicsViolation` di lapisan transport.
- **Jaringan lokal/privat ditolak** (loopback, RFC 1918, link-local, CGNAT),
  diperiksa pada alamat literal, hasil DNS, dan setiap lompatan redirect.
- **Fail closed.** Bila resolusi DNS gagal sehingga tujuan tak terbukti
  publik, permintaan ditolak (`DestinationUnverified`).
- **Laju adaptif.** `Retry-After` dihormati; host yang membalas 429/503
  diturunkan lajunya dan pulih perlahan. Berlaku juga saat mengejar
  ketertinggalan setelah proses lama berhenti.
- **Peramban** dijalankan dengan konteks sekali pakai dan pencegat rute yang
  membatalkan permintaan bukan-GET dan tujuan privat. Satu kali muat halaman
  lalu tangkap layar; tidak ada pengisian formulir, klik, atau unduhan.

Pengecualian yang disengaja: `src/llm/adapters/` memakai `httpx` langsung
karena pemanggilan model memerlukan POST dan sering menuju `localhost`.
Batas §11 mengatur pengamatan terhadap situs yang diteliti, bukan pemanggilan
alat analisis sendiri. Jalur itu tidak boleh dipakai mengambil situs mana pun.

---

## Keputusan teknis (bahan Bab IV)

1. **Pengambil ubin ditulis sendiri dalam Python murni.** Jalur baca
   static-ct-api hanyalah berkas statis di balik HTTP GET; parsing biner
   `TileLeaf` ±100 baris. Satu bahasa memudahkan replikasi.
2. **Tanda tangan checkpoint tidak diverifikasi** — sistem ini monitor
   deteksi, bukan auditor log.
3. **404 pada ubin ekor tidak memajukan posisi** — spec mewajibkan log
   menyajikan ubin parsial untuk ukuran pohon yang sudah di-checkpoint, jadi
   404 hampir selalu berarti "belum tersebar", bukan "rusak".
4. **Penolakan label yang dibangkitkan mesin.** Token merek pendek muncul
   kebetulan di dalam pengenal acak (`52d83bca` → "bca"). Tiga aturan: UUID,
   heksadesimal murni ≥ 8 karakter, dan pergantian kelas angka/huruf > 2 pada
   label ≥ 8 karakter. Penerapan ulang atas data terkumpul mencoret
   **603 dari 3.242 kandidat (18,6%)** sebagai positif palsu.
5. **SLD pendek memakai varian confusable, bukan jarak edit.** Pada ruang tiga
   huruf, tetangga berjarak 1 sebagian besar institusi sah lain (`bpn.go.id`
   vs `bkn.go.id`). Substitusi khas penyaru (i/l/1, o/0, rn/m) tetap
   tertangkap (`brl.co.id`).
6. **Skor Penilai A dibatasi 100, skor mentah tetap disimpan.** Jumlah bobot
   maksimum 140; `details_json` menyimpan skor mentah dan seluruh sinyal.
7. **Presisi waktu Penilai A dalam mikrodetik.** Berjalan ~31 µs per kandidat,
   sehingga `duration_ms` saja selalu membulat ke 0 dan tak berguna untuk
   perbandingan; `details_json.duration_us` yang dipakai ekspor.
8. **Normalisasi Penilai B tidak memakai `cos × 100`.** Pada model multibahasa
   dua frasa tak berkaitan tetap menghasilkan ~0,2-0,4. Dipakai penskalaan
   linear dari `[0,30 , 0,85]`; kemiripan mentah tetap disimpan agar ambang
   dapat diulang tanpa menghitung ulang embedding.
9. **Backend embedding dapat ditukar.** `sentence-transformers` gagal dimuat
   di mesin ini karena **Windows Application Control memblokir DLL PyTorch**
   (`WinError 4551`). Sistem otomatis memakai `fastembed` (ONNX Runtime,
   bertanda tangan Microsoft) dengan **bobot model yang sama persis**, jadi
   hasilnya tetap dapat direplikasi di lingkungan yang mengizinkan torch.
10. **Safe Browsing memakai v5**, bukan v4 yang dukungannya berakhir
    31 Maret 2027 — di tengah periode pengumpulan data. v5 berbasis awalan
    hash 4 byte, sehingga domain yang ditanyakan tidak pernah terkirim utuh.
11. **Konteks target Penilai C dipangkas.** Bukan seluruh daftar dikirim tiap
    panggilan, melainkan target yang cocok (dari `matched_target_id`) plus tiga
    pembanding dari kategori yang sama, dipilih deterministik.
12. **Punycode didekode sebelum pencocokan leksikal, di penyaring maupun
    Penilai A.** Bentuk mentah A-label adalah `xn--<ascii>-<ekor base36>`, dan
    ekor base36 kerap memuat rangkaian huruf yang kebetulan sama dengan token
    merek — `xn--aerft-koc2588bca.ph` (aslinya `aeroflot.ph`) sempat tercatat
    sebagai penyaruan BCA. Sebaliknya, menilai bentuk mentah membuat Penilai A
    kehilangan 25-45 poin pada domain IDN, justru pada kelas serangan
    homoglyph yang paling ingin ditangkap.
13. **Aturan UUID hanya berlaku bila tokennya berada di dalam UUID.**
    Memeriksa seluruh hostname akan membuang pola hosting phishing yang lazim:
    `<merek>-<kata tempelan>.<uuid kontainer>.<penyedia>` (Azure Blob,
    Cloudflare Workers/Pages).
14. **Varian confusable dikunci pada label, bukan label+akhiran.** Penyaru
    jarang memakai akhiran yang sama dengan aslinya (`brl.top`, bukan
    `brl.co.id`).
15. **Waktu dari SQLite dinormalkan ke UTC sadar-zona** (`src/db.py:as_utc`).
    SQLite tidak menyimpan offset zona, sehingga `DateTime(timezone=True)`
    mengembalikan nilai *naive*; mengurangkannya dengan `utcnow()` melempar
    `TypeError` dan sempat mematikan seluruh proses ingest saat restart —
    kehilangan data permanen, karena entri CT tidak dapat diambil surut.
16. **Kalibrasi Penilai B per model.** Rentang kerja tiap model sangat
    berbeda: MiniLM menyebar di 0,28-1,00 sementara e5-large hanya di
    0,79-0,92. Jendela tunggal membuat **100% kandidat e5 berskor >= 71**
    (median 99) dan resolusi peringkat hilang. Konstanta per model ada di
    `KALIBRASI`; ukur ulang dengan `python -m src.scorers.calibrate_embedding`.
17. **Hash penuh Safe Browsing dipetakan ke HIMPUNAN domain.** Apex, `www`,
    dan subdomain kerap muncul bersama pada satu sertifikat dan menghasilkan
    ekspresi identik; memakai satu nilai membuat domain yang benar-benar
    terdaftar tidak pernah dapat hit, dan hit-nya tercatat pada domain
    saudara yang tidak terdaftar.

## Perbandingan dua model embedding (diwajibkan bagian 7)

Diukur atas 400 kandidat nyata, CPU, backend `fastembed`:

| | MiniLM-L12-v2 | multilingual-e5-large |
|---|---|---|
| Waktu proses / kandidat | **1,50 ms** | 14,62 ms |
| Skor median | 45 | 34 |
| Kandidat >= 41 | 232 | 140 |
| Kandidat >= 71 | 87 | 38 |
| Target terdekat = target penyaring | 47% | **82%** |

Korelasi peringkat Spearman antar-model: **0,539** — cukup rendah, artinya
keduanya benar-benar mengurutkan kandidat secara berbeda dan pemilihan model
berpengaruh nyata. e5-large sepuluh kali lebih lambat tetapi jauh lebih tepat
mengaitkan domain ke institusi yang benar.

---

## Batasan yang harus dinyatakan di Bab IV

- **Keunggulan waktu dari OpenPhish, URLhaus, dan Safe Browsing adalah batas
  atas.** Ketiganya tidak memberi tahu kapan sebuah domain *mulai* terdaftar,
  hanya kapan kita mendeteksi kemunculannya; dengan poll harian, angkanya bisa
  melebih-lebihkan hingga satu interval poll. Hanya PhishTank yang menyertakan
  `submission_time` sehingga angkanya eksak. Kolom `ketepatan` di
  `keunggulan-waktu.csv` menandai keduanya.
- **Kandidat tanpa label manual dan tanpa kemunculan di daftar hitam dihitung
  sebagai negatif.** Asumsi ini ditandai `diasumsikan_negatif` pada kolom
  `basis_label`, dan menaikkan presisi semu bila pelabelan manual belum
  menyeluruh.
- **Penyaring berorientasi recall.** Ambang jarak edit yang longgar tetap
  meloloskan tetangga benign (`genius.com` → `jenius`, `ticket` → `tiket`).
  Ini disengaja: memeringkat adalah tugas ketiga penilai.
- **Latensi Penilai C bergantung beban mesin.** Setiap baris menyimpan
  penanda waktu sehingga pengukuran dapat disaring per rentang waktu. Pada
  mesin ini (Qwen3-4B Q4 di CPU) median 10,5 detik per kandidat, sehingga
  menilai seluruh ~2.600 kandidat memakan waktu sekitar 7-8 jam.
- **Token Penilai C dilaporkan per panggilan, bukan per domain.** Angka per
  baris adalah hasil pembagian rata sekelompok, dengan sisanya dilekatkan ke
  baris pertama agar totalnya tetap persis.

---

## Struktur

```
src/
  config.py            # semua pengaturan via .env
  ethics.py            # penjaga §11 — WAJIB untuk semua HTTP pengamatan
  db.py                # skema §8 + Store
  migrate.py           # migrasi non-destruktif + cadangan otomatis
  export.py            # tujuh CSV keluaran bagian 10
  ingest/              # loglist, checkpoint, tiles, entries, certs, run, stats
  filter/              # penyaring kandidat, penolak label acak, refilter
  scorers/             # rule, embedding, tokenize, llm_scorer, run_*, report
  llm/                 # base, schema, cache, context, prompts/, adapters/, rescore
  verify/              # passive (DNS/HTTP/Playwright), run
  blacklist/           # sources (4 sumber), run
  api/                 # FastAPI + kueri bersama
  dashboard/templates/ # HTMX + Tailwind
data/
  targets.yaml         # artefak penelitian — kurasi manual!
  exports/             # CSV
  screenshots/
  backups/             # cadangan basis data sebelum tiap migrasi
scripts/               # Task Scheduler
tests/                 # pytest
```
