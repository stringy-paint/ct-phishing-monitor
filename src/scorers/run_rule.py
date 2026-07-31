"""Jalankan Penilai A atas kandidat tersimpan.

    python -m src.scorers.run_rule              # nilai yang belum dinilai
    python -m src.scorers.run_rule --all        # nilai ulang semuanya
    python -m src.scorers.run_rule --limit 500

Skor ditulis ke tabel ``scores`` dengan ``scorer='rule'`` beserta
``duration_ms`` per kandidat (bukan rata-rata batch) supaya Bab V dapat
melaporkan median waktu proses per penilai.
"""

from __future__ import annotations

import argparse
import logging
import time

from sqlalchemy import select

from src.config import get_settings
from src.db import Certificate, Domain, Score, create_session_factory, save_score
from src.filter.candidates import load_targets
from src.scorers.rule import CertContext, RuleScorer

logger = logging.getLogger("scorer.rule")


def main() -> None:
    parser = argparse.ArgumentParser(description="Penilai A — aturan berbobot")
    parser.add_argument("--all", action="store_true", help="nilai ulang semua kandidat")
    parser.add_argument("--limit", type=int, help="batasi jumlah kandidat")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level="WARNING" if args.quiet else "INFO", format="%(message)s"
    )

    settings = get_settings()
    sf = create_session_factory(settings.db_url)
    scorer = RuleScorer(load_targets(settings.targets_path))

    with sf() as s:
        q = (
            select(Domain, Certificate)
            .join(Certificate, Domain.certificate_id == Certificate.id)
            .where(Domain.is_candidate.is_(True))
        )
        if not args.all:
            sudah = select(Score.domain_id).where(Score.scorer == "rule")
            q = q.where(Domain.id.notin_(sudah))
        q = q.order_by(Domain.id)
        if args.limit:
            q = q.limit(args.limit)
        rows = s.execute(q).all()

        if not rows:
            print("Tidak ada kandidat yang perlu dinilai.")
            return

        durasi_us: list[int] = []
        for i, (domain, cert) in enumerate(rows, 1):
            t0 = time.perf_counter_ns()
            verdict = scorer.score(
                domain.domain,
                target_id=domain.matched_target_id,
                cert=CertContext(
                    issuer=cert.issuer,
                    not_before=cert.not_before,
                    not_after=cert.not_after,
                ),
            )
            us = (time.perf_counter_ns() - t0) // 1000
            durasi_us.append(us)
            # Penilai A berjalan jauh di bawah 1 ms, sehingga duration_ms saja
            # akan selalu 0 dan tak berguna untuk perbandingan Bab V. Kolom
            # skema tetap diisi (wajib), presisi mikrodetik disimpan di details.
            details = verdict.details()
            details["duration_us"] = us
            save_score(
                s,
                domain_id=domain.id,
                scorer="rule",
                score=verdict.skor,
                details=details,
                duration_ms=max(1, round(us / 1000)),
            )
            if i % 500 == 0:
                s.commit()
                logger.info("  %d/%d dinilai...", i, len(rows))
        s.commit()

    durasi_us.sort()
    median = durasi_us[len(durasi_us) // 2] if durasi_us else 0
    p95 = durasi_us[int(len(durasi_us) * 0.95)] if durasi_us else 0
    print(f"Penilai A selesai: {len(rows)} kandidat dinilai.")
    print(
        f"Waktu proses median: {median} us (p95 {p95} us, "
        f"total {sum(durasi_us)/1e6:.2f} s)"
    )


if __name__ == "__main__":
    main()
