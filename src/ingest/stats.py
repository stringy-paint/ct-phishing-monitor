"""Ringkasan isi basis data — untuk memverifikasi kriteria selesai Tahap 1.

    python -m src.ingest.stats
"""

from __future__ import annotations

from sqlalchemy import func, select

from src.config import get_settings
from src.db import Certificate, Domain, LogPosition, create_session_factory


def main() -> None:
    settings = get_settings()
    sf = create_session_factory(settings.db_url)
    with sf() as s:
        n_certs = s.scalar(select(func.count(Certificate.id))) or 0
        n_domains = s.scalar(select(func.count(Domain.id))) or 0

        print(f"Sertifikat tersimpan : {n_certs}")
        print(f"Domain kandidat      : {n_domains}")

        print("\nKandidat per target:")
        rows = s.execute(
            select(Domain.matched_target_id, func.count(Domain.id))
            .group_by(Domain.matched_target_id)
            .order_by(func.count(Domain.id).desc())
        ).all()
        for target_id, count in rows:
            print(f"  {target_id or '(tanpa target)':30s} {count}")

        print("\nPosisi per log:")
        for p in s.scalars(select(LogPosition)).all():
            lag = p.tree_size - p.next_index
            print(
                f"  {p.description[:50]:50s} pos={p.next_index:>12d} "
                f"pohon={p.tree_size:>12d} lag={lag:>8d} ({p.updated_at:%Y-%m-%d %H:%M})"
            )

        print("\nKandidat terbaru:")
        for d in s.scalars(
            select(Domain).order_by(Domain.first_seen_at.desc()).limit(15)
        ).all():
            print(f"  {d.first_seen_at:%m-%d %H:%M}  {d.domain}  -> {d.matched_target_id}")


if __name__ == "__main__":
    main()
