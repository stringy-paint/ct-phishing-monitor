"""Penilai C — model bahasa (spesifikasi bagian 7), lewat adaptor bagian 4.

Alur satu kelompok:

1. Ambil dari cache berkunci ``(provider, model_id, prompt_version, domain)``.
2. Sisanya disusun menjadi prompt berversi + konteks target yang relevan saja.
3. Keluaran divalidasi; gagal -> ulangi dengan instruksi lebih tegas.
4. Tetap gagal -> tandai ``belum_dinilai`` dan LANJUTKAN.

Modul ini tidak tahu penyedia mana yang dipakai; semuanya lewat
``LLMProvider``.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from src.llm.base import LLMProvider, LLMVerdict
from src.llm.context import bangun_konteks
from src.llm.prompts import muat_prompt
from src.filter.candidates import Target

logger = logging.getLogger("scorer.llm")


@dataclass
class BatchStats:
    dari_cache: int = 0
    dinilai: int = 0
    belum_dinilai: int = 0
    latensi: list[int] = field(default_factory=list)


def bangun_prompt(
    prompt_version: str,
    targets: list[Target],
    kandidat: list[tuple[str, str | None]],
) -> str:
    """kandidat = [(domain, target_id)]."""
    konteks = bangun_konteks(targets, [t for _, t in kandidat])
    daftar = "\n".join(f"- {d}" for d, _ in kandidat)
    return muat_prompt(prompt_version).format(
        konteks_target=konteks, daftar_domain=daftar
    )


async def score_candidates(
    provider: LLMProvider,
    targets: list[Target],
    kandidat: list[tuple[str, str | None]],
    *,
    prompt_version: str,
    batch_size: int,
    max_concurrency: int,
    cached: dict[str, LLMVerdict] | None = None,
) -> tuple[list[LLMVerdict], BatchStats]:
    cached = cached or {}
    stats = BatchStats()

    hasil: list[LLMVerdict] = []
    perlu: list[tuple[str, str | None]] = []
    for domain, target_id in kandidat:
        v = cached.get(domain)
        if v is not None:
            hasil.append(v)
            stats.dari_cache += 1
        else:
            perlu.append((domain, target_id))

    if not perlu:
        return hasil, stats

    kelompok = [perlu[i : i + batch_size] for i in range(0, len(perlu), batch_size)]
    gate = asyncio.Semaphore(max_concurrency)

    async def kerjakan(grup: list[tuple[str, str | None]]) -> list[LLMVerdict]:
        async with gate:
            prompt = bangun_prompt(prompt_version, targets, grup)
            return await provider.score_batch_prompt(prompt, [d for d, _ in grup])

    for batch_hasil in await asyncio.gather(*(kerjakan(g) for g in kelompok)):
        for v in batch_hasil:
            hasil.append(v)
            if v.dinilai:
                stats.dinilai += 1
                stats.latensi.append(v.latency_ms)
            else:
                stats.belum_dinilai += 1

    return hasil, stats
