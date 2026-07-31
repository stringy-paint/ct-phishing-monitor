"""Pengambilan dinamis daftar log CT static-ct-api (spesifikasi bagian 6.1).

Daftar diambil dari log list v3 resmi yang dipakai peramban; disaring hanya
``tiled_logs`` (arsitektur static-ct-api) berstatus ``usable``. Alamat log
tidak pernah ditulis tetap di kode.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx

logger = logging.getLogger(__name__)

# Interval temporal shard mengacu pada notAfter sertifikat, bukan waktu kini.
# Sertifikat baru (masa berlaku maks. 398 hari) hanya bisa masuk shard yang
# intervalnya memuat notAfter-nya — shard lebih jauh dari itu pasti kosong.
_MAX_CERT_LIFETIME_DAYS = 398


@dataclass(frozen=True)
class CTLog:
    log_id: str
    description: str
    monitoring_url: str
    operator: str


def _parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def fetch_usable_tiled_logs(
    client: httpx.AsyncClient,
    log_list_url: str,
    now: datetime | None = None,
) -> list[CTLog]:
    now = now or datetime.now(timezone.utc)
    horizon = now + timedelta(days=_MAX_CERT_LIFETIME_DAYS)

    resp = await client.get(log_list_url)
    resp.raise_for_status()
    data = resp.json()

    logs: list[CTLog] = []
    for operator in data.get("operators", []):
        for tl in operator.get("tiled_logs", []):
            state = tl.get("state") or {}
            if "usable" not in state:
                continue
            monitoring_url = tl.get("monitoring_url")
            if not monitoring_url:
                continue

            interval = tl.get("temporal_interval") or {}
            try:
                start = _parse_ts(interval["start_inclusive"])
                end = _parse_ts(interval["end_exclusive"])
            except (KeyError, ValueError):
                # Tanpa interval yang jelas, tetap pantau — lebih baik
                # kelebihan pantau daripada kehilangan data.
                start, end = now, horizon

            if end <= now:
                continue  # shard sudah kedaluwarsa
            if start > horizon:
                continue  # shard terlalu jauh di masa depan — pasti kosong

            logs.append(
                CTLog(
                    log_id=tl.get("log_id", monitoring_url),
                    description=tl.get("description", monitoring_url),
                    monitoring_url=monitoring_url,
                    operator=operator.get("name", "?"),
                )
            )

    logger.info("Daftar log: %d tiled log usable yang relevan", len(logs))
    return logs
