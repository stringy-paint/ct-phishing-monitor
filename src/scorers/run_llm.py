"""Jalankan Penilai C atas kandidat tersimpan.

    python -m src.scorers.run_llm --limit 100
    python -m src.scorers.run_llm --provider openai_compatible --model <nama>

Hasil disimpan BERDAMPINGAN: satu baris ``scores`` per
(domain, scorer='llm', provider, model_id, prompt_version). Menilai ulang
dengan model lain tidak menimpa hasil model sebelumnya, sehingga perbandingan
antar-model di Bab V tersedia tanpa mengulang pengumpulan data.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import statistics
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import and_, select

from src.cascade import Cascade
from src.cohort import score_query
from src.config import get_settings
from src.db import Domain, Score, create_session_factory, save_score
from src.filter.candidates import load_targets
from src.llm import cache as llm_cache
from src.llm.adapters import buat_provider
from src.llm.base import BELUM_DINILAI
from src.scorers.llm_scorer import score_candidates

logger = logging.getLogger("scorer.llm")


async def main_async(args) -> None:
    settings = get_settings()
    sf = create_session_factory(settings.db_url)
    targets = load_targets(settings.targets_path)

    frozen = json.loads(args.cascade.read_text(encoding="utf-8")) if args.cascade else None
    prompt_version = args.prompt_version or settings.prompt_version
    if frozen:
        expected = frozen["identities"]["llm"]
        actual = [args.provider or settings.llm_provider, args.model or settings.llm_model, prompt_version]
        if actual != expected:
            raise ValueError("identitas LLM berbeda dari kalibrasi cascade")
        if urlsplit(args.base_url or settings.llm_base_url).hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("cascade penelitian memakai LLM lokal")

    provider = buat_provider(
        provider=args.provider,
        model=args.model,
        base_url=args.base_url,
        api_key=args.api_key,
        prompt_version=args.prompt_version,
    )

    print(
        f"Penilai C: provider={provider.name} model={provider.model_id} "
        f"prompt={prompt_version}"
    )
    if not await provider.health_check():
        print("Penyedia tidak dapat dihubungi — berhenti.")
        return

    with sf() as s:
        q = select(Domain.id, Domain.domain, Domain.matched_target_id).where(
            Domain.is_candidate.is_(True)
        )
        if frozen:
            policy = Cascade(**frozen["cascade"])
            rule = (
                score_query("rule", frozen["identities"]["rule"]).with_only_columns(Score.score)
                .where(Score.domain_id == Domain.id)
                .order_by(Score.computed_at.desc(), Score.id.desc()).limit(1).scalar_subquery()
            )
            q = q.where(rule >= policy.low, rule < policy.high)
        if not args.all:
            # Lewati yang SUDAH berhasil dinilai oleh identitas ini; baris
            # belum_dinilai (skor -1) sengaja ikut dicoba lagi.
            sudah = select(Score.domain_id).where(
                and_(
                    Score.scorer == "llm",
                    Score.provider == provider.name,
                    Score.model_id == provider.model_id,
                    Score.prompt_version == prompt_version,
                    Score.score >= 0,
                )
            )
            q = q.where(Domain.id.notin_(sudah))
        if args.domain:
            q = q.where(Domain.domain.in_(args.domain))
        q = q.order_by(Domain.first_seen_at.desc())
        if args.limit:
            q = q.limit(args.limit)
        rows = s.execute(q).all()

        if not rows:
            print("Tidak ada kandidat yang perlu dinilai.")
            return

        by_domain = {d: i for i, d, _ in rows}
        kandidat = [(d, t) for _, d, t in rows]
        # --all berarti "hitung ulang", jadi cache sengaja dilewati; kalau
        # tidak, opsi itu tidak akan pernah benar-benar memanggil model.
        cached = (
            {}
            if args.all
            else llm_cache.ambil(
                s,
                provider=provider.name,
                model_id=provider.model_id,
                prompt_version=prompt_version,
                domains=[d for d, _ in kandidat],
            )
        )

    print(
        f"{len(kandidat)} kandidat ({len(cached)} sudah ada di cache), "
        f"kelompok {settings.llm_batch_size}, konkurensi {settings.llm_max_concurrency}"
    )

    hasil, stats = await score_candidates(
        provider,
        targets,
        kandidat,
        prompt_version=prompt_version,
        batch_size=settings.llm_batch_size,
        max_concurrency=settings.llm_max_concurrency,
        cached=cached,
    )

    with sf() as s:
        llm_cache.simpan(s, hasil)
        for v in hasil:
            domain_id = by_domain.get(v.domain)
            if domain_id is None:
                continue
            save_score(
                s,
                domain_id=domain_id,
                scorer="llm",
                score=v.skor if v.dinilai else BELUM_DINILAI,
                details={
                    "institusi_tertuju": v.institusi_tertuju,
                    "alasan": v.alasan,
                    "status": "dinilai" if v.dinilai else "belum_dinilai",
                },
                duration_ms=v.latency_ms,
                provider=v.provider,
                model_id=v.model_id,
                prompt_version=v.prompt_version,
                prompt_tokens=v.prompt_tokens,
                completion_tokens=v.completion_tokens,
            )
        s.commit()

    print(
        f"\nSelesai: {stats.dinilai} dinilai, {stats.dari_cache} dari cache, "
        f"{stats.belum_dinilai} belum_dinilai (akan dicoba lagi nanti)."
    )
    if stats.latensi:
        # Median, bukan rata-rata: server bersama menghasilkan pencilan.
        print(
            f"Latensi per kandidat — median {statistics.median(stats.latensi):.0f} ms, "
            f"min {min(stats.latensi)} ms, maks {max(stats.latensi)} ms"
        )


def tambah_argumen(p: argparse.ArgumentParser) -> None:
    p.add_argument("--provider", help="timpa LLM_PROVIDER")
    p.add_argument("--model", help="timpa LLM_MODEL")
    p.add_argument("--base-url", help="timpa LLM_BASE_URL")
    p.add_argument("--api-key", help="timpa LLM_API_KEY")
    p.add_argument("--prompt-version", help="timpa PROMPT_VERSION")
    p.add_argument("--limit", type=int)
    p.add_argument("--all", action="store_true", help="nilai ulang termasuk yang sudah")
    p.add_argument("--cascade", type=Path, help="kalibrasi JSON; panggil LLM hanya untuk zona abu-abu")
    p.add_argument(
        "--domain",
        action="append",
        help="nilai domain tertentu saja (boleh diulang) — berguna untuk memeriksa satu kasus",
    )


def main() -> None:
    p = argparse.ArgumentParser(description="Penilai C — model bahasa")
    tambah_argumen(p)
    args = p.parse_args()
    logging.basicConfig(level="INFO", format="%(message)s")
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
