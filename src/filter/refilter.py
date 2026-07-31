"""Terapkan ulang penyaring kandidat pada domain yang sudah tersimpan.

    python -m src.filter.refilter --dry-run   # hitung saja
    python -m src.filter.refilter             # tandai positif palsu

Domain yang tidak lagi lolos penyaring TIDAK dihapus — hanya ditandai
``is_candidate = 0`` beserta ``filtered_out_at``/``filtered_out_reason``.
Dengan begitu angka "berapa yang tersaring keluar" tetap dapat dilaporkan di
Bab V, dan keputusan penyaringan tetap dapat ditinjau ulang.
"""

from __future__ import annotations

import argparse
from collections import Counter

from sqlalchemy import select

from src.config import get_settings
from src.db import Domain, create_session_factory, utcnow
from src.filter.candidates import CandidateFilter, load_targets


def main() -> None:
    parser = argparse.ArgumentParser(description="Penyaringan ulang kandidat lama")
    parser.add_argument("--dry-run", action="store_true", help="hitung tanpa menulis")
    parser.add_argument(
        "--restore",
        action="store_true",
        help="kembalikan domain yang kini lolos lagi (mis. setelah targets.yaml diperluas)",
    )
    parser.add_argument("--show", type=int, default=15, help="contoh yang ditampilkan")
    args = parser.parse_args()

    settings = get_settings()
    sf = create_session_factory(settings.db_url)
    filt = CandidateFilter(load_targets(settings.targets_path))

    dropped: list[tuple[str, str | None]] = []
    restored: list[str] = []
    retarget: list[tuple[str, str | None, str | None]] = []
    total = 0

    with sf() as s:
        domains = s.scalars(select(Domain)).all()
        total = len(domains)
        for d in domains:
            result = filt.match(d.domain)
            if not result.is_candidate:
                if d.is_candidate:
                    dropped.append((d.domain, d.matched_target_id))
                    if not args.dry_run:
                        d.is_candidate = False
                        d.filtered_out_at = utcnow()
                        d.filtered_out_reason = "penyaring-diperketat"
                continue

            if not d.is_candidate and args.restore:
                restored.append(d.domain)
                if not args.dry_run:
                    d.is_candidate = True
                    d.filtered_out_at = None
                    d.filtered_out_reason = None

            if d.is_candidate and d.matched_target_id != result.target_id:
                retarget.append((d.domain, d.matched_target_id, result.target_id))
            if not args.dry_run and d.is_candidate:
                d.matched_target_id = result.target_id
                d.filter_reason = result.reason
        if not args.dry_run:
            s.commit()
        # Dihitung ulang dari basis data, bukan total dikurangi yang BARU
        # dicoret — jika tidak, pencoretan dari sesi sebelumnya hilang dari
        # hitungan dan angkanya terlalu besar.
        aktif = sum(1 for d in domains if d.is_candidate)

    print(f"Domain diperiksa        : {total}")
    print(f"Baru tersaring keluar   : {len(dropped)}")
    print(f"Kandidat aktif sekarang : {aktif}")
    print(f"Total tersaring keluar  : {total - aktif}")
    if args.restore:
        print(f"Dikembalikan          : {len(restored)}")
    if retarget:
        print(f"Atribusi target berubah: {len(retarget)}")

    if dropped:
        per_target = Counter(t or "(tanpa target)" for _, t in dropped)
        print("\nTersaring keluar per target sebelumnya:")
        for target, n in per_target.most_common():
            print(f"  {target:40s} {n}")
        print(f"\nContoh ({min(args.show, len(dropped))} dari {len(dropped)}):")
        for domain, target in dropped[: args.show]:
            print(f"  {domain}  (dulu -> {target})")

    if args.dry_run:
        print("\n(dry-run: tidak ada yang diubah)")


if __name__ == "__main__":
    main()
