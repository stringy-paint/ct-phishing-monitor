"""Jalankan verifikasi pasif atas kandidat, prioritas skor Penilai A tertinggi.

    python -m src.verify.run                    # batch default
    python -m src.verify.run --limit 100
    python -m src.verify.run --min-score 60
    python -m src.verify.run --no-screenshot    # DNS + HTTP saja (lebih cepat)
    python -m src.verify.run --recheck          # periksa ulang yang sudah lama

Domain phishing berumur pendek, sehingga urutan pengerjaan penting: kandidat
berskor tinggi diverifikasi lebih dulu, lalu yang paling baru terlihat.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import func, or_, select

from src.config import get_settings
from src.db import Domain, Score, Verification, create_session_factory, utcnow
from src.ethics import create_client
from src.verify.passive import Screenshotter, verify_domain

logger = logging.getLogger("verify")


def pilih_kandidat(
    sf, limit: int, min_score: int, recheck: bool,
    observe_since: datetime | None = None, interval_minutes: int = 60,
) -> list[tuple[int, str, int]]:
    """(domain_id, domain, skor) terurut prioritas."""
    settings = get_settings()
    with sf() as s:
        skor_terakhir = (
            select(Score.domain_id, func.max(Score.score).label("skor"))
            .where(Score.scorer == "rule")
            .group_by(Score.domain_id)
            .subquery()
        )
        verifikasi_terakhir = (
            select(
                Verification.domain_id,
                func.max(Verification.checked_at).label("terakhir"),
            )
            .group_by(Verification.domain_id)
            .subquery()
        )
        q = (
            select(
                Domain.id,
                Domain.domain,
                func.coalesce(skor_terakhir.c.skor, 0),
            )
            .join(skor_terakhir, skor_terakhir.c.domain_id == Domain.id, isouter=True)
            .join(
                verifikasi_terakhir,
                verifikasi_terakhir.c.domain_id == Domain.id,
                isouter=True,
            )
            .where(
                Domain.is_candidate.is_(True),
                func.coalesce(skor_terakhir.c.skor, 0) >= min_score,
            )
        )
        if observe_since is not None:
            batas = utcnow() - timedelta(minutes=interval_minutes)
            q = q.where(
                Domain.first_seen_at >= observe_since,
                or_(verifikasi_terakhir.c.terakhir.is_(None), verifikasi_terakhir.c.terakhir < batas),
            ).order_by(verifikasi_terakhir.c.terakhir.asc().nulls_first(), Domain.first_seen_at)
            return [tuple(r) for r in s.execute(q.limit(limit)).all()]
        if recheck:
            batas = utcnow() - timedelta(days=settings.verify_recheck_days)
            q = q.where(
                or_(
                    verifikasi_terakhir.c.terakhir.is_(None),
                    verifikasi_terakhir.c.terakhir < batas,
                )
            )
        else:
            q = q.where(verifikasi_terakhir.c.terakhir.is_(None))

        q = q.order_by(
            func.coalesce(skor_terakhir.c.skor, 0).desc(),
            Domain.first_seen_at.desc(),
        ).limit(limit)
        return [tuple(r) for r in s.execute(q).all()]


async def main_async(args) -> None:
    settings = get_settings()
    sf = create_session_factory(settings.db_url)

    kandidat = pilih_kandidat(
        sf, args.limit, args.min_score, args.recheck, args.observe_since, args.interval_minutes,
    )
    if not kandidat:
        print("Tidak ada kandidat yang perlu diverifikasi.")
        return

    print(
        f"Memverifikasi {len(kandidat)} kandidat "
        f"(skor >= {args.min_score}, konkurensi {settings.verify_max_concurrency})"
    )

    gate = asyncio.Semaphore(settings.verify_max_concurrency)
    hasil = []

    async def kerjakan(shooter, client, domain_id: int, domain: str, skor: int):
        async with gate:
            r = await verify_domain(domain, client, shooter)
            hasil.append((domain_id, r, r.checked_at or utcnow()))
            status = (
                f"HTTP {r.http_status}" if r.http_status else (r.error or "tidak aktif")
            )
            logger.info(
                "  [%3d] %-50s %s%s",
                skor, domain[:50], status,
                "  [screenshot]" if r.screenshot_path else "",
            )

    async with create_client(timeout=settings.verify_timeout_s) as client:
        shooter_cm = (
            Screenshotter(
                Path(settings.screenshot_dir),
                settings.verify_timeout_s,
                settings.screenshot_width,
                settings.screenshot_height,
            )
            if not args.no_screenshot
            else None
        )
        if shooter_cm is not None:
            async with shooter_cm as shooter:
                await asyncio.gather(
                    *(kerjakan(shooter, client, i, d, s) for i, d, s in kandidat)
                )
        else:
            await asyncio.gather(
                *(kerjakan(None, client, i, d, s) for i, d, s in kandidat)
            )

    with sf() as s:
        for domain_id, r, checked_at in hasil:
            s.add(
                Verification(
                    domain_id=domain_id,
                    dns_resolves=r.dns_resolves,
                    http_status=r.http_status,
                    login_form=r.login_form,
                    screenshot_path=r.screenshot_path,
                    checked_at=checked_at,
                    ip_addresses=",".join(r.ip_addresses) or None,
                    final_url=r.final_url,
                    page_title=r.page_title,
                    error=r.error,
                    duration_ms=r.duration_ms,
                )
            )
        s.commit()

    hidup = sum(1 for _, r, _ in hasil if r.http_status and 200 <= r.http_status < 400)
    resolve_ok = sum(1 for _, r, _ in hasil if r.dns_resolves)
    shots = sum(1 for _, r, _ in hasil if r.screenshot_path)
    durasi = sorted(r.duration_ms for _, r, _ in hasil)
    median = durasi[len(durasi) // 2] if durasi else 0
    print(
        f"\nSelesai: {len(hasil)} diperiksa, {resolve_ok} resolve DNS, "
        f"{hidup} membalas HTTP 2xx/3xx, {shots} tangkapan layar.\n"
        f"Waktu median per kandidat: {median} ms"
    )


def main() -> None:
    p = argparse.ArgumentParser(description="Verifikasi pasif (§11: hanya pengamatan)")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--min-score", type=int, default=None)
    p.add_argument("--no-screenshot", action="store_true")
    p.add_argument("--recheck", action="store_true", help="periksa ulang yang kedaluwarsa")
    p.add_argument("--observe-since", type=datetime.fromisoformat, help="mulai kohor go-live (ISO UTC)")
    p.add_argument("--interval-minutes", type=int, default=60)
    args = p.parse_args()
    if args.interval_minutes < 1 or (args.limit is not None and args.limit < 1):
        p.error("interval dan limit harus positif")

    settings = get_settings()
    if args.limit is None:
        args.limit = settings.verify_batch_size
    if args.min_score is None:
        args.min_score = 0 if args.observe_since else settings.verify_min_rule_score
    if args.observe_since:
        if args.observe_since.utcoffset() != timedelta(0) or args.min_score != 0:
            p.error("observasi go-live memakai waktu UTC dan tanpa filter skor")
        args.no_screenshot = True

    logging.basicConfig(level="INFO", format="%(message)s")
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
