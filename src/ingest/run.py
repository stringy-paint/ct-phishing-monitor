"""Loop utama pipa data Tahap 1.

Jalankan dari akar proyek:

    python -m src.ingest.run            # berjalan terus, poll berkala
    python -m src.ingest.run --once     # satu siklus per log, lalu berhenti

Sifat wajib (spesifikasi bagian 4.5/6.1/9):
- posisi entri terakhir per log disimpan -> proses dapat dilanjutkan;
- kegagalan satu log tidak menghentikan log lain (backoff per log);
- sertifikat rusak dilewati dan dihitung, bukan mematikan pipa.

Perbedaan penting antara dua jenis kegagalan ubin:

``EntryParseError`` bersifat deterministik (byte-nya memang rusak) — ubin
dilewati permanen dan dihitung. ``TileNotFound`` (404) biasanya *sementara*:
spec tlog-tiles mewajibkan log menyajikan ubin parsial untuk setiap ukuran
pohon yang sudah diterbitkan checkpoint-nya, jadi 404 pada ubin ekor hampir
selalu berarti "belum tersebar ke CDN", bukan "rusak". Posisi TIDAK dimajukan
untuk kasus ini; siklus berikutnya mencoba lagi.

Pengendalian laju (batas etika §11). Log publik dijalankan sukarela oleh
operator seperti Let's Encrypt, IPng, dan Geomys. Karena itu:

* penjaga etika menghormati ``Retry-After`` dan menurunkan laju host yang
  membalas 429/503 (lihat ``src/ethics.py``);
* jumlah ubin per siklus dibatasi, sehingga **pengejaran ketertinggalan**
  setelah proses lama berhenti tidak berubah menjadi ledakan permintaan;
* log yang berulang kali menolak dikunjungi makin jarang, dan tingkat
  penaltinya disimpan ke basis data agar bertahan lintas restart;
* jumlah log yang diproses bersamaan dibatasi semaphore.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx

from src.config import get_settings
from src.db import Store, create_session_factory, utcnow
from src.ethics import EthicsViolation, RateLimited, create_client
from src.filter.candidates import CandidateFilter, load_targets
from src.ingest.checkpoint import parse_checkpoint
from src.ingest.entries import EntryParseError, parse_entry_bundle
from src.ingest.certs import parse_certificate
from src.ingest.loglist import CTLog, fetch_usable_tiled_logs
from src.ingest.tiles import TILE_WIDTH, TileNotFound, fetch_data_tile

logger = logging.getLogger("ingest")

_MAX_CT_TIMESTAMP_MS = 253402300799999
_MAX_BACKOFF_S = 900.0
_MAX_TILE_MISSES = 10
_MAX_THROTTLE_LEVEL = 6


@dataclass
class CycleStats:
    entries: int = 0
    candidates: int = 0
    new_domains: int = 0
    cert_failures: int = 0
    tile_failures: int = 0
    lag: int = 0

    def add(self, other: "CycleStats") -> None:
        for f in ("entries", "candidates", "new_domains", "cert_failures", "tile_failures"):
            setattr(self, f, getattr(self, f) + getattr(other, f))


class MissTracker:
    """Menghitung kegagalan berturut-turut pada ubin yang sama, per log."""

    def __init__(self) -> None:
        self._state: dict[str, tuple[int, int]] = {}

    def record(self, log_id: str, tile_index: int) -> int:
        prev_tile, count = self._state.get(log_id, (-1, 0))
        count = count + 1 if prev_tile == tile_index else 1
        self._state[log_id] = (tile_index, count)
        return count

    def clear(self, log_id: str) -> None:
        self._state.pop(log_id, None)


async def run_cycle(
    client: httpx.AsyncClient,
    log: CTLog,
    store: Store,
    filt: CandidateFilter,
    totals: CycleStats,
    misses: MissTracker,
) -> CycleStats:
    stats = CycleStats()
    try:
        await _run_cycle_inner(client, log, store, filt, stats, misses)
    finally:
        # Pekerjaan yang sudah tersimpan ke DB tetap dihitung meskipun siklus
        # gagal di tengah jalan — agar ringkasan tidak melaporkan nol palsu.
        totals.add(stats)
    return stats


async def _run_cycle_inner(
    client: httpx.AsyncClient,
    log: CTLog,
    store: Store,
    filt: CandidateFilter,
    stats: CycleStats,
    misses: MissTracker,
) -> None:
    settings = get_settings()

    resp = await client.get(log.monitoring_url.rstrip("/") + "/checkpoint")
    resp.raise_for_status()
    cp = parse_checkpoint(resp.text)

    pos, _throttle, _cooldown = await store.get_log_state(log.log_id)
    if pos is None:
        # Pertama kali melihat log ini: mulai dari ekor (data CT tidak bisa
        # diambil surut; menunggu berarti kehilangan data — bagian 9 Tahap 1).
        pos = max(0, cp.tree_size - settings.ingest_backfill_tiles * TILE_WIDTH)
        await store.set_position(log.log_id, log.description, pos, cp.tree_size)
        logger.info("[%s] posisi awal: %d (pohon %d)", log.description, pos, cp.tree_size)

    budget = settings.ingest_max_entries_per_poll
    tiles_left = settings.ingest_max_tiles_per_cycle
    while pos < cp.tree_size and stats.entries < budget and tiles_left > 0:
        tiles_left -= 1
        tile_index, offset = divmod(pos, TILE_WIDTH)
        try:
            raw = await fetch_data_tile(client, log.monitoring_url, tile_index, cp.tree_size)
            entries = parse_entry_bundle(raw)
        except EntryParseError as exc:
            # Byte rusak: deterministik, mencoba ulang tidak menolong.
            stats.tile_failures += 1
            logger.warning(
                "[%s] ubin %d rusak, dilewati: %s", log.description, tile_index, exc
            )
            pos = min((tile_index + 1) * TILE_WIDTH, cp.tree_size)
            await store.set_position(log.log_id, log.description, pos, cp.tree_size)
            continue
        except TileNotFound as exc:
            if not _handle_tile_miss(log, tile_index, exc, stats, misses):
                break
            pos = min((tile_index + 1) * TILE_WIDTH, cp.tree_size)
            await store.set_position(log.log_id, log.description, pos, cp.tree_size)
            continue

        # Ubin penuh dapat memuat entri di luar checkpoint (mis. ubin parsial
        # sudah dipangkas). Berhenti di tree_size agar tidak diproses dua kali.
        end = min(len(entries), cp.tree_size - tile_index * TILE_WIDTH)
        if end <= offset:
            # Tidak ada kemajuan yang mungkin: badan terpotong tepat di batas
            # entri, atau log menjawab 200 dengan entri lebih sedikit dari
            # yang dijanjikan. Tanpa penjaga ini, ubin yang sama akan diambil
            # berulang tanpa henti.
            if not _handle_tile_miss(
                log, tile_index,
                f"ubin hanya berisi {len(entries)} entri, butuh > {offset}",
                stats, misses,
            ):
                break
            pos = min((tile_index + 1) * TILE_WIDTH, cp.tree_size)
            await store.set_position(log.log_id, log.description, pos, cp.tree_size)
            continue

        misses.clear(log.log_id)

        for i in range(offset, end):
            entry = entries[i]
            entry_index = tile_index * TILE_WIDTH + i
            info = parse_certificate(entry.cert_der)
            stats.entries += 1
            if info is None:
                stats.cert_failures += 1
                continue
            logged_at = None
            if entry.timestamp_ms <= _MAX_CT_TIMESTAMP_MS:
                logged_at = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(
                    milliseconds=entry.timestamp_ms,
                )
            for domain in info.domains:
                result = filt.match(domain)
                if not result.is_candidate:
                    continue
                stats.candidates += 1
                is_new = await store.add_candidate(
                    log_id=log.log_id,
                    entry_index=entry_index,
                    domain=domain,
                    matched_target_id=result.target_id,
                    filter_reason=result.reason,
                    issuer=info.issuer,
                    serial_hash=info.serial_hash,
                    not_before=info.not_before,
                    not_after=info.not_after,
                    ct_logged_at=logged_at,
                )
                if is_new:
                    stats.new_domains += 1
                    logger.info(
                        "[%s] KANDIDAT %s (target=%s, alasan=%s)",
                        log.description, domain, result.target_id, result.reason,
                    )

        pos = tile_index * TILE_WIDTH + end
        await store.set_position(log.log_id, log.description, pos, cp.tree_size)

    stats.lag = cp.tree_size - pos


def _handle_tile_miss(
    log: CTLog,
    tile_index: int,
    exc: object,
    stats: CycleStats,
    misses: MissTracker,
) -> bool:
    """True bila ubin harus dilewati permanen, False bila siklus dihentikan
    agar posisi tidak dimajukan dan ubin dicoba lagi pada siklus berikutnya."""
    count = misses.record(log.log_id, tile_index)
    if count < _MAX_TILE_MISSES:
        logger.info(
            "[%s] ubin %d belum tersedia (%d/%d), dicoba lagi nanti: %s",
            log.description, tile_index, count, _MAX_TILE_MISSES, exc,
        )
        return False
    stats.tile_failures += 1
    logger.warning(
        "[%s] ubin %d gagal %d kali berturut-turut, dilewati: %s",
        log.description, tile_index, count, exc,
    )
    misses.clear(log.log_id)
    return True


def _is_backpressure(exc: BaseException) -> float | None:
    """Detik tunggu yang diminta, bila pengecualian menandakan penolakan laju."""
    if isinstance(exc, RateLimited):
        return exc.retry_after_s
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (429, 503):
        from src.ethics import _parse_retry_after

        return _parse_retry_after(exc.response.headers.get("retry-after")) or 60.0
    return None


async def poll_log_loop(
    client: httpx.AsyncClient,
    log: CTLog,
    store: Store,
    filt: CandidateFilter,
    once: bool,
    totals: CycleStats,
    gate: asyncio.Semaphore,
) -> None:
    settings = get_settings()
    misses = MissTracker()
    failures = 0

    try:
        _, throttle, cooldown_until = await store.get_log_state(log.log_id)
        if cooldown_until is not None:
            # Penalti dari sesi sebelumnya tetap dihormati setelah restart.
            remaining = (cooldown_until - utcnow()).total_seconds()
            if remaining > 0 and not once:
                logger.info(
                    "[%s] masih dalam masa tunggu %.0f detik dari sesi sebelumnya",
                    log.description, remaining,
                )
                await asyncio.sleep(min(remaining, _MAX_BACKOFF_S))
    except Exception as exc:
        # Membaca keadaan tersimpan tidak boleh mematikan task; kegagalan di
        # sini pernah menghentikan SELURUH proses ingest lewat asyncio.gather.
        logger.warning(
            "[%s] gagal membaca keadaan penalti (%s) — mulai dari nol",
            log.description, exc,
        )
        throttle = 0

    while True:
        try:
            async with gate:
                stats = await run_cycle(client, log, store, filt, totals, misses)
            failures = 0
            if throttle:
                throttle -= 1  # satu siklus mulus -> longgarkan setingkat
                await store.set_throttle(log.log_id, throttle, None)
            if stats.entries:
                logger.info(
                    "[%s] siklus: %d entri, %d kandidat (%d domain baru), "
                    "%d cert gagal, lag %d",
                    log.description, stats.entries, stats.candidates,
                    stats.new_domains, stats.cert_failures, stats.lag,
                )
        except EthicsViolation:
            raise  # pelanggaran etika sengaja fatal — jangan pernah ditelan
        except Exception as exc:
            failures += 1
            wait = _is_backpressure(exc)
            if wait is not None:
                throttle = min(_MAX_THROTTLE_LEVEL, throttle + 1)
                delay = min(max(wait, settings.ingest_poll_seconds * 2**throttle), _MAX_BACKOFF_S)
                await store.set_throttle(
                    log.log_id,
                    throttle,
                    utcnow() + timedelta(seconds=delay),
                    log.description,
                )
                logger.warning(
                    "[%s] menolak laju; tingkat penalti %d, jeda %.0f detik",
                    log.description, throttle, delay,
                )
                if once:
                    return
                await asyncio.sleep(delay)
                continue
            logger.warning("[%s] siklus gagal (%d): %s", log.description, failures, exc)

        if once:
            return

        # Interval dasar diacak agar log tidak dikunjungi serempak; tingkat
        # penalti memperjarang kunjungan ke log yang sedang bermasalah.
        delay = settings.ingest_poll_seconds * (1 + random.random() * 0.25) * (2**throttle)
        if failures:
            delay = max(
                delay, settings.ingest_poll_seconds * (2 ** min(failures, 10))
            )
        await asyncio.sleep(min(delay, _MAX_BACKOFF_S))


async def main(once: bool = False, log_filter: str | None = None) -> CycleStats:
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    session_factory = create_session_factory(settings.db_url)
    store = Store(session_factory)
    filt = CandidateFilter(load_targets(settings.targets_path))
    totals = CycleStats()
    gate = asyncio.Semaphore(settings.ingest_max_concurrent_logs)

    async with create_client() as client:
        logs = await fetch_usable_tiled_logs(client, settings.ct_log_list_url)
        if log_filter:
            logs = [l for l in logs if log_filter.lower() in l.description.lower()]
        if not logs:
            logger.error("Tidak ada log usable yang cocok — berhenti.")
            return totals
        logger.info(
            "Memantau %d log (maks %d bersamaan, %d ubin/siklus):",
            len(logs), settings.ingest_max_concurrent_logs,
            settings.ingest_max_tiles_per_cycle,
        )
        for l in logs:
            logger.info("  - %s (%s)", l.description, l.monitoring_url)

        tasks = [
            asyncio.create_task(
                poll_log_loop(client, l, store, filt, once, totals, gate)
            )
            for l in logs
        ]
        try:
            await asyncio.gather(*tasks)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pipa data CT Tahap 1")
    parser.add_argument("--once", action="store_true", help="satu siklus lalu berhenti")
    parser.add_argument("--log-filter", help="hanya log yang deskripsinya memuat teks ini")
    args = parser.parse_args()

    totals = asyncio.run(main(once=args.once, log_filter=args.log_filter))
    if args.once:
        print(
            f"\nRingkasan: {totals.entries} entri diproses, "
            f"{totals.candidates} kecocokan kandidat, {totals.new_domains} domain baru, "
            f"{totals.cert_failures} sertifikat gagal parse, "
            f"{totals.tile_failures} ubin dilewati."
        )
