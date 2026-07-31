"""Lihat dan ekspor hasil penilaian dari baris perintah.

    python -m src.scorers.report --top 30
    python -m src.scorers.report --scorer rule --min-score 60 --csv data/exports/rule.csv
    python -m src.scorers.report --target bank-central-asia --top 20

Berguna sebelum dasbor jadi: hasil sudah dapat diperiksa dan diekspor.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from sqlalchemy import select

from src.config import get_settings
from src.db import Certificate, Domain, Score, create_session_factory


def main() -> None:
    p = argparse.ArgumentParser(description="Laporan skor kandidat")
    p.add_argument("--scorer", default="rule", choices=["rule", "embedding", "llm"])
    p.add_argument("--top", type=int, default=25)
    p.add_argument("--min-score", type=int, default=0)
    p.add_argument("--target", help="saring per target_id")
    p.add_argument("--csv", help="tulis seluruh hasil (bukan hanya --top) ke berkas CSV")
    args = p.parse_args()

    settings = get_settings()
    sf = create_session_factory(settings.db_url)

    with sf() as s:
        q = (
            select(Domain, Score, Certificate)
            .join(Score, Score.domain_id == Domain.id)
            .join(Certificate, Domain.certificate_id == Certificate.id)
            .where(Score.scorer == args.scorer, Score.score >= args.min_score)
        )
        if args.target:
            q = q.where(Domain.matched_target_id == args.target)
        rows = s.execute(q.order_by(Score.score.desc(), Domain.first_seen_at.desc())).all()

    if not rows:
        print("Belum ada skor. Jalankan dulu: python -m src.scorers.run_rule")
        return

    print(f"{len(rows)} kandidat berskor >= {args.min_score} (penilai: {args.scorer})\n")
    print(f"{'skor':>4}  {'domain':<52} {'target':<28} sinyal")
    print("-" * 130)
    for domain, score, _cert in rows[: args.top]:
        try:
            details = json.loads(score.details_json or "{}")
            sinyal = ",".join(x["nama"] for x in details.get("sinyal", []))
        except (json.JSONDecodeError, TypeError, KeyError):
            sinyal = ""
        print(
            f"{score.score:>4}  {domain.domain[:52]:<52} "
            f"{(domain.matched_target_id or '-')[:28]:<28} {sinyal}"
        )

    if args.csv:
        out = Path(args.csv)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(
                [
                    "domain", "skor", "skor_mentah", "target_id", "alasan_penyaring",
                    "sinyal", "first_seen_at", "issuer", "not_before", "not_after",
                    "scorer", "provider", "model_id", "prompt_version", "duration_ms",
                ]
            )
            for domain, score, cert in rows:
                try:
                    details = json.loads(score.details_json or "{}")
                except json.JSONDecodeError:
                    details = {}
                w.writerow(
                    [
                        domain.domain,
                        score.score,
                        details.get("skor_mentah", ""),
                        domain.matched_target_id or "",
                        domain.filter_reason or "",
                        "|".join(x["nama"] for x in details.get("sinyal", [])),
                        domain.first_seen_at.isoformat() if domain.first_seen_at else "",
                        cert.issuer,
                        cert.not_before.isoformat() if cert.not_before else "",
                        cert.not_after.isoformat() if cert.not_after else "",
                        score.scorer,
                        score.provider,
                        score.model_id,
                        score.prompt_version,
                        score.duration_ms,
                    ]
                )
        print(f"\nCSV ditulis: {out}  ({len(rows)} baris)")


if __name__ == "__main__":
    main()
