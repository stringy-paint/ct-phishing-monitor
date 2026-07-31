"""Poll daftar hitam dan hitung keunggulan waktu deteksi.

    python -m src.blacklist.run              # poll semua sumber
    python -m src.blacklist.run --source openphish
    python -m src.blacklist.run --force      # abaikan jeda poll harian

**Keunggulan waktu** = selisih jam antara saat domain pertama kali kita lihat
di log CT (``domains.first_seen_at``) dan saat domain itu muncul di daftar
hitam. Nilai positif berarti sistem ini lebih dulu.

Catatan metodologis yang WAJIB masuk Bab IV: OpenPhish, URLhaus, dan Safe
Browsing tidak memberi tahu kapan sebuah domain *mulai* terdaftar — yang kita
tahu hanya kapan kita *mendeteksi* kemunculannya. Karena poll dijalankan
harian, angka keunggulan waktu dari ketiga sumber itu adalah **batas atas**
yang bisa melebih-lebihkan hingga satu interval poll. PhishTank menyertakan
``submission_time`` sehingga angkanya eksak. Kolom ``first_listed_at`` hanya
diisi bila sumbernya benar-benar memberi tahu; bila kosong, ``detected_at``
yang dipakai sebagai perkiraan.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select

from src.blacklist.sources import (
    fetch_openphish,
    fetch_phishtank,
    fetch_urlhaus,
    lookup_gsb,
)
from src.config import get_settings
from src.db import (
    BlacklistHit,
    BlacklistPollState,
    Domain,
    create_session_factory,
    utcnow,
)
from src.ethics import create_client

logger = logging.getLogger("blacklist")

FEED_SOURCES = {
    "openphish": fetch_openphish,
    "phishtank": fetch_phishtank,
    "urlhaus": fetch_urlhaus,
}


async def main_async(args) -> None:
    settings = get_settings()
    sf = create_session_factory(settings.db_url)

    with sf() as s:
        rows = s.execute(
            select(Domain.id, Domain.domain, Domain.first_seen_at).where(
                Domain.is_candidate.is_(True)
            )
        ).all()
    kandidat = {d: (i, seen) for i, d, seen in rows}
    if not kandidat:
        print("Belum ada kandidat.")
        return
    print(f"Mencocokkan {len(kandidat)} kandidat dengan daftar hitam...")

    pilihan = [args.source] if args.source else list(FEED_SOURCES) + ["gsb"]
    hasil = []

    async with create_client() as client:
        for nama in pilihan:
            if not args.force and _terlalu_cepat(sf, nama, settings.blacklist_poll_hours):
                print(f"  {nama:12s} dilewati (baru saja di-poll)")
                continue
            if nama == "gsb":
                r = await lookup_gsb(client, kandidat.keys())
            else:
                r = await FEED_SOURCES[nama](client, set(kandidat))
            hasil.append(r)
            if r.error:
                print(f"  {nama:12s} GAGAL: {r.error}")
            else:
                print(
                    f"  {nama:12s} {r.entries_seen:>8} entri diperiksa, "
                    f"{len(r.hits)} cocok dengan kandidat kita"
                )

    baru = 0
    with sf() as s:
        for r in hasil:
            state = s.get(BlacklistPollState, r.source) or BlacklistPollState(
                source=r.source
            )
            state.last_polled_at = utcnow()
            state.last_error = r.error
            if not r.error:
                state.last_ok_at = utcnow()
                state.entries_seen = r.entries_seen
            s.merge(state)

            for domain, listed_at in r.hits.items():
                domain_id, first_seen = kandidat[domain]
                ada = s.scalar(
                    select(BlacklistHit).where(
                        BlacklistHit.domain_id == domain_id,
                        BlacklistHit.source == r.source,
                    )
                )
                if ada is not None:
                    continue  # pertahankan waktu deteksi pertama
                detected = utcnow()
                acuan = listed_at or detected
                lead = None
                if first_seen is not None:
                    if first_seen.tzinfo is None:
                        first_seen = first_seen.replace(tzinfo=acuan.tzinfo)
                    lead = (acuan - first_seen).total_seconds() / 3600.0
                s.add(
                    BlacklistHit(
                        domain_id=domain_id,
                        source=r.source,
                        first_listed_at=listed_at,
                        detected_at=detected,
                        lead_time_hours=lead,
                    )
                )
                baru += 1
        s.commit()

    print(f"\n{baru} kecocokan baru dicatat.")
    if baru:
        _ringkas_keunggulan(sf)


def _terlalu_cepat(sf, source: str, jam: int) -> bool:
    with sf() as s:
        state = s.get(BlacklistPollState, source)
        if state is None or state.last_polled_at is None:
            return False
        last = state.last_polled_at
        if last.tzinfo is None:
            last = last.replace(tzinfo=utcnow().tzinfo)
        return utcnow() - last < timedelta(hours=jam)


def _ringkas_keunggulan(sf) -> None:
    with sf() as s:
        rows = s.execute(
            select(BlacklistHit.source, BlacklistHit.lead_time_hours).where(
                BlacklistHit.lead_time_hours.isnot(None)
            )
        ).all()
    if not rows:
        return
    per_sumber: dict[str, list[float]] = {}
    for source, lead in rows:
        per_sumber.setdefault(source, []).append(lead)
    print("\nKeunggulan waktu (jam) — median, karena sebarannya berekor panjang:")
    for source, leads in sorted(per_sumber.items()):
        leads.sort()
        median = leads[len(leads) // 2]
        print(
            f"  {source:12s} n={len(leads):<5} median={median:>8.1f}  "
            f"min={leads[0]:>8.1f}  maks={leads[-1]:>8.1f}"
        )


def main() -> None:
    p = argparse.ArgumentParser(description="Poll daftar hitam + keunggulan waktu")
    p.add_argument("--source", choices=list(FEED_SOURCES) + ["gsb"])
    p.add_argument("--force", action="store_true", help="abaikan jeda poll")
    args = p.parse_args()
    logging.basicConfig(level="INFO", format="%(message)s")
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
