# CT Phishing Monitor

Purwarupa penelitian untuk mendeteksi penyaruan domain institusi Indonesia dari log Certificate Transparency (CT) dan menguji pemblokiran DNS pada resolver laboratorium.

## Alur program

1. Pengumpul membaca log `static-ct-api`, mengurai ubin sertifikat, dan menyimpan posisi baca setiap log.
2. Program mengekstrak nama lengkap domain (FQDN), menyaringnya terhadap `data/targets.yaml`, lalu menyimpan kandidat ke SQLite.
3. Heuristik, embedding, dan LLM lokal memberi skor independen. Program eksperimen menyiapkan sampel untuk dua pelabel, melatih baseline ML, mengalibrasi ambang pada periode pertama, dan menguji pada periode kedua.
4. Mode cascade memanggil LLM untuk kandidat di zona abu-abu. Modul proteksi mengekspor RPZ dan EDL dari keputusan blokir serta membandingkan waktu CT, go-live, blokir yang terkonfirmasi, dan kemunculan pada daftar hitam.

## Mulai di Windows

Jalankan dari akar proyek dengan PowerShell.

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
& $py -m src.migrate
& $py -m src.ingest.run --once
& $py -m src.ingest.stats
```

Gunakan `src.ingest.run` tanpa `--once` untuk pengumpulan berkelanjutan. Jalankan Ollama dengan model yang tercantum di `.env`, lalu cek koneksi sebelum menjalankan penilai LLM.

```powershell
& $py -m src.scorers.run_rule
& $py -m src.scorers.run_embedding
& $py -m src.llm.health
& $py -m src.scorers.run_llm
& $py -m src.api.app
```

Dasbor tersedia di [127.0.0.1:8000](http://127.0.0.1:8000). Untuk tangkapan layar, pasang Chromium melalui `& $py -m playwright install chromium`.

## Eksperimen dan lab

| Modul | Fungsi |
|---|---|
| `src.verify.run` | Pemeriksaan pasif DNS dan HTTP, termasuk pencatatan go-live teramati. |
| `src.blacklist.run` | Pemeriksaan sumber daftar hitam dan pencatatan waktu kemunculan. |
| `src.cohort` | Pembuatan kohor temporal dan lembar untuk dua pelabel. |
| `src.experiment calibrate` | Pelatihan baseline dan kalibrasi pada data periode pertama. |
| `src.experiment evaluate` | Evaluasi periode kedua, perbandingan DomainLynx jika prediksinya tersedia, dan persiapan ekspor dataset. |
| `src.scorers.run_llm --cascade` | Penilaian LLM khusus zona abu-abu dengan konfigurasi hasil kalibrasi. |
| `src.protection build`, `confirm`, `timeline` | Ekspor kebijakan, konfirmasi blokir pada resolver lab, dan laporan garis waktu. |

Jalankan modul dengan `python -m` dan gunakan `--help` untuk melihat parameter. Konfigurasi layanan, model, dan sumber data tersedia di `.env.example`.

## Pengujian

```powershell
& $py -m pytest -m "not llm"
& $py -m pytest -m llm
```

Rangkaian `llm` memakai Ollama dan model lokal di konfigurasi proyek. Pengujian blokir DNS dijalankan pada resolver Unbound laboratorium.
