"""Prompt berversi untuk Penilai C (spesifikasi bagian 7).

Setiap perubahan isi prompt WAJIB menaikkan versi (v1 -> v2) karena
``prompt_version`` ikut menjadi kunci cache dan kunci identitas baris skor.
Mengubah v1 di tempat akan membuat hasil lama tidak dapat direplikasi.

Riwayat:

* **v1** — versi yang diuji manual oleh peneliti. Versi sebelumnya yang
  ambigu membuat model menilai "apakah ini institusi Indonesia" alih-alih
  "apakah ini MENYARU institusi Indonesia", sehingga ``tokopedia.com``
  (domain resmi) mendapat skor 90. v1 mendefinisikan arti tiap rentang skor
  secara eksplisit dan menyatakan domain resmi bernilai 0; setelah itu
  ``tokopedia.com`` turun menjadi 0.
"""

from __future__ import annotations

from pathlib import Path

_DIR = Path(__file__).resolve().parent


def muat_prompt(version: str) -> str:
    path = _DIR / f"{version}.txt"
    if not path.exists():
        tersedia = sorted(p.stem for p in _DIR.glob("*.txt"))
        raise FileNotFoundError(
            f"prompt versi {version!r} tidak ada; tersedia: {tersedia}"
        )
    return path.read_text(encoding="utf-8")
