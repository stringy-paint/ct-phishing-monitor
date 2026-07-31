"""Jalankan Penilai B atas kandidat tersimpan.

    python -m src.scorers.run_embedding
    python -m src.scorers.run_embedding --model intfloat/multilingual-e5-small

Seperti Penilai C, hasil model berbeda disimpan BERDAMPINGAN: kunci baris
skor memuat ``model_id``, sehingga perbandingan dua model embedding (yang
diwajibkan spesifikasi bagian 7) tersedia tanpa menghitung ulang.
"""

from __future__ import annotations

import argparse
import logging
import statistics
import time

from sqlalchemy import and_, select

from src.config import get_settings
from src.db import Domain, Score, create_session_factory, save_score
from src.filter.candidates import load_targets
from src.scorers.embedding import EmbeddingScorer

logger = logging.getLogger("scorer.embedding")


def main() -> None:
    p = argparse.ArgumentParser(description="Penilai B — embedding semantik")
    p.add_argument("--model", help="timpa EMBEDDING_MODEL")
    p.add_argument("--limit", type=int)
    p.add_argument("--all", action="store_true", help="nilai ulang termasuk yang sudah")
    args = p.parse_args()

    logging.basicConfig(level="INFO", format="%(message)s")
    settings = get_settings()
    model_name = args.model or settings.embedding_model
    sf = create_session_factory(settings.db_url)
    targets = load_targets(settings.targets_path)

    scorer = EmbeddingScorer(
        targets, model_name, settings.embedding_cache_dir,
        settings.embedding_backend or None,
    )

    with sf() as s:
        q = select(Domain.id, Domain.domain).where(Domain.is_candidate.is_(True))
        if not args.all:
            sudah = select(Score.domain_id).where(
                and_(Score.scorer == "embedding", Score.model_id == model_name)
            )
            q = q.where(Domain.id.notin_(sudah))
        q = q.order_by(Domain.id)
        if args.limit:
            q = q.limit(args.limit)
        rows = s.execute(q).all()

        if not rows:
            print("Tidak ada kandidat yang perlu dinilai.")
            return

        print(f"Menilai {len(rows)} kandidat dengan {model_name} ...")
        durasi: list[float] = []
        batch = settings.embedding_batch_size
        for i in range(0, len(rows), batch):
            potongan = rows[i : i + batch]
            t0 = time.perf_counter_ns()
            verdicts = scorer.score_batch([d for _, d in potongan])
            per_item = (time.perf_counter_ns() - t0) / 1e6 / len(potongan)
            for (domain_id, _domain), v in zip(potongan, verdicts):
                durasi.append(per_item)
                save_score(
                    s,
                    domain_id=domain_id,
                    scorer="embedding",
                    score=v.skor,
                    details=v.details(),
                    duration_ms=max(1, round(per_item)),
                    model_id=model_name,
                )
            if (i // batch) % 10 == 0:
                s.commit()
                logger.info("  %d/%d ...", min(i + batch, len(rows)), len(rows))
        s.commit()

    print(f"\nPenilai B selesai: {len(rows)} kandidat, model {model_name}")
    print(
        f"Waktu proses per kandidat — median {statistics.median(durasi):.2f} ms, "
        f"total {sum(durasi)/1000:.1f} s"
    )


if __name__ == "__main__":
    main()
