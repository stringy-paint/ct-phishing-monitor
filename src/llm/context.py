"""Penyusun konteks target untuk prompt Penilai C.

Spesifikasi bagian 7 meminta daftar target disertakan sebagai konteks. Namun
mengirim SELURUH daftar (55+ institusi) di setiap panggilan memboroskan
konteks dan justru menurunkan ketepatan.

Penyaring sudah menyimpan ``matched_target_id``, jadi cukup dikirim:

* target yang cocok untuk tiap domain dalam kelompok, dan
* dua sampai tiga target lain dari kategori yang sama sebagai pembanding.

Pembanding dipilih deterministik (urut abjad) supaya hasilnya dapat
direplikasi — penting karena prompt ikut menentukan hasil penelitian.
"""

from __future__ import annotations

from src.filter.candidates import Target

PEMBANDING_PER_KATEGORI = 3


def bangun_konteks(
    targets: list[Target], target_ids: list[str | None]
) -> str:
    by_id = {t.target_id: t for t in targets}
    by_kategori: dict[str, list[Target]] = {}
    for t in targets:
        by_kategori.setdefault(t.kategori, []).append(t)
    for daftar in by_kategori.values():
        daftar.sort(key=lambda t: t.target_id)

    terpilih: dict[str, Target] = {}
    for tid in target_ids:
        t = by_id.get(tid or "")
        if t is None:
            continue
        terpilih[t.target_id] = t
        n = 0
        for lain in by_kategori.get(t.kategori, []):
            if lain.target_id == t.target_id or lain.target_id in terpilih:
                continue
            terpilih[lain.target_id] = lain
            n += 1
            if n >= PEMBANDING_PER_KATEGORI:
                break

    if not terpilih:
        return (
            "Konteks: tidak ada target spesifik yang cocok; nilai berdasarkan "
            "pengetahuan umum tentang institusi Indonesia."
        )

    baris = [
        "Daftar domain RESMI institusi Indonesia (gunakan untuk membedakan",
        "yang asli dari yang meniru):",
    ]
    for t in sorted(terpilih.values(), key=lambda x: (x.kategori, x.target_id)):
        domains = ", ".join(t.domain_sah)
        baris.append(f"- {t.nama_kanonik} ({t.kategori}): {domains}")
    return "\n".join(baris)
