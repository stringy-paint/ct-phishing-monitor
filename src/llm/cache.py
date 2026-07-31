"""Cache penilaian model bahasa berkunci identitas (spesifikasi bagian 4.5).

Kunci cache = ``(provider, model_id, prompt_version, domain)``.

Ini bukan detail teknis kecil: memakai nama domain saja sebagai kunci akan
membuat pergantian model atau kenaikan versi prompt diam-diam memakai hasil
model lama — dan seluruh perbandingan antar-model di Bab V menjadi tidak sah.
Dengan kunci gabungan, mengganti salah satu komponen otomatis membatalkan
cache lama tanpa perlu menghapus apa pun.
"""

from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.db import LLMCache, utcnow
from src.llm.base import LLMVerdict


def _kunci(provider: str, model_id: str, prompt_version: str, domain: str) -> tuple:
    return (provider, model_id, prompt_version, domain.strip().lower())


def ambil(
    session: Session,
    *,
    provider: str,
    model_id: str,
    prompt_version: str,
    domains: list[str],
) -> dict[str, LLMVerdict]:
    if not domains:
        return {}
    ternormalisasi = {d.strip().lower(): d for d in domains}
    rows = session.scalars(
        select(LLMCache).where(
            LLMCache.provider == provider,
            LLMCache.model_id == model_id,
            LLMCache.prompt_version == prompt_version,
            LLMCache.domain.in_(list(ternormalisasi)),
        )
    ).all()

    hasil: dict[str, LLMVerdict] = {}
    for row in rows:
        try:
            data = json.loads(row.verdict_json)
        except json.JSONDecodeError:
            continue
        asli = ternormalisasi.get(row.domain, row.domain)
        hasil[asli] = LLMVerdict(
            skor=data["skor"],
            institusi_tertuju=data.get("institusi_tertuju"),
            alasan=data.get("alasan", ""),
            provider=row.provider,
            model_id=row.model_id,
            prompt_version=row.prompt_version,
            latency_ms=data.get("latency_ms", 0),
            prompt_tokens=data.get("prompt_tokens"),
            completion_tokens=data.get("completion_tokens"),
            domain=asli,
        )
    return hasil


def simpan(session: Session, verdicts: list[LLMVerdict]) -> int:
    """Simpan verdict yang benar-benar dinilai. Yang gagal TIDAK di-cache,
    agar percobaan berikutnya tidak mewarisi kegagalan sementara."""
    n = 0
    for v in verdicts:
        if not v.dinilai or not v.domain:
            continue
        domain = v.domain.strip().lower()
        ada = session.scalar(
            select(LLMCache).where(
                LLMCache.provider == v.provider,
                LLMCache.model_id == v.model_id,
                LLMCache.prompt_version == v.prompt_version,
                LLMCache.domain == domain,
            )
        )
        payload = json.dumps(
            {
                "skor": v.skor,
                "institusi_tertuju": v.institusi_tertuju,
                "alasan": v.alasan,
                "latency_ms": v.latency_ms,
                "prompt_tokens": v.prompt_tokens,
                "completion_tokens": v.completion_tokens,
            },
            ensure_ascii=False,
        )
        if ada is None:
            session.add(
                LLMCache(
                    provider=v.provider,
                    model_id=v.model_id,
                    prompt_version=v.prompt_version,
                    domain=domain,
                    verdict_json=payload,
                    created_at=utcnow(),
                )
            )
            n += 1
        else:
            ada.verdict_json = payload
            ada.created_at = utcnow()
    return n
