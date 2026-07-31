"""Bandingkan dua model embedding (diwajibkan spesifikasi bagian 7).

    python -m src.scorers.compare_embedding
    python -m src.scorers.compare_embedding --limit 500 --csv data/exports/embedding-banding.csv

Menilai kandidat yang sama dengan dua model, lalu melaporkan: waktu muat,
waktu proses median per kandidat, sebaran skor, korelasi peringkat antar-model,
dan contoh domain yang paling berbeda penilaiannya.
"""

from __future__ import annotations

import argparse
import csv
import statistics
import time
from pathlib import Path

from sqlalchemy import select

from src.config import get_settings
from src.db import Domain, create_session_factory
from src.filter.candidates import load_targets
from src.scorers.embedding import EmbeddingScorer

MODEL_A = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MODEL_B = "intfloat/multilingual-e5-large"


def spearman(a: list[float], b: list[float]) -> float:
    """Korelasi peringkat Spearman tanpa scipy."""

    def peringkat(x: list[float]) -> list[float]:
        urut = sorted(range(len(x)), key=lambda i: x[i])
        r = [0.0] * len(x)
        i = 0
        while i < len(urut):
            j = i
            while j + 1 < len(urut) and x[urut[j + 1]] == x[urut[i]]:
                j += 1
            rata = (i + j) / 2 + 1
            for k in range(i, j + 1):
                r[urut[k]] = rata
            i = j + 1
        return r

    ra, rb = peringkat(a), peringkat(b)
    n = len(a)
    if n < 2:
        return float("nan")
    mra, mrb = sum(ra) / n, sum(rb) / n
    pembilang = sum((ra[i] - mra) * (rb[i] - mrb) for i in range(n))
    penyebut = (
        sum((ra[i] - mra) ** 2 for i in range(n)) * sum((rb[i] - mrb) ** 2 for i in range(n))
    ) ** 0.5
    return pembilang / penyebut if penyebut else float("nan")


def main() -> None:
    p = argparse.ArgumentParser(description="Bandingkan dua model embedding")
    p.add_argument("--model-a", default=MODEL_A)
    p.add_argument("--model-b", default=MODEL_B)
    p.add_argument("--limit", type=int, default=400)
    p.add_argument("--csv")
    args = p.parse_args()

    settings = get_settings()
    sf = create_session_factory(settings.db_url)
    targets = load_targets(settings.targets_path)

    with sf() as s:
        rows = s.execute(
            select(Domain.domain, Domain.matched_target_id)
            .where(Domain.is_candidate.is_(True))
            .order_by(Domain.id)
            .limit(args.limit)
        ).all()
    domains = [d for d, _ in rows]
    target_asli = {d: t for d, t in rows}
    if not domains:
        print("Belum ada kandidat.")
        return

    hasil = {}
    for nama in (args.model_a, args.model_b):
        t0 = time.perf_counter()
        scorer = EmbeddingScorer(
            targets, nama, settings.embedding_cache_dir,
            settings.embedding_backend or None,
        )
        waktu_muat = time.perf_counter() - t0

        t1 = time.perf_counter_ns()
        verdicts = scorer.score_batch(domains)
        total_ms = (time.perf_counter_ns() - t1) / 1e6
        hasil[nama] = {
            "verdicts": verdicts,
            "waktu_muat_s": waktu_muat,
            "ms_per_kandidat": total_ms / len(domains),
        }

    print(f"\nPerbandingan model embedding atas {len(domains)} kandidat\n" + "=" * 78)
    for nama, h in hasil.items():
        skor = [v.skor for v in h["verdicts"]]
        cocok = sum(
            1
            for v, d in zip(h["verdicts"], domains)
            if target_asli[d] and v.target_id == target_asli[d]
        )
        print(f"\n{nama}")
        print(f"  waktu muat model          : {h['waktu_muat_s']:.1f} s")
        print(f"  waktu proses per kandidat : {h['ms_per_kandidat']:.2f} ms")
        print(
            f"  skor: median {statistics.median(skor):.0f}, "
            f"rata-rata {statistics.mean(skor):.1f}, maks {max(skor)}"
        )
        print(f"  skor >= 41                : {sum(1 for x in skor if x >= 41)}")
        print(f"  skor >= 71                : {sum(1 for x in skor if x >= 71)}")
        print(
            f"  target terdekat sama dengan penyaring: {cocok}/{len(domains)} "
            f"({100*cocok/len(domains):.0f}%)"
        )

    va = hasil[args.model_a]["verdicts"]
    vb = hasil[args.model_b]["verdicts"]
    rho = spearman([v.skor for v in va], [v.skor for v in vb])
    print(f"\nKorelasi peringkat Spearman antar-model: {rho:.3f}")

    beda = sorted(
        zip(domains, va, vb), key=lambda x: abs(x[1].skor - x[2].skor), reverse=True
    )
    print("\nSepuluh domain dengan penilaian paling berbeda:")
    print(f"  {'domain':<50} {'A':>4} {'B':>4}  frasa")
    for d, a, b in beda[:10]:
        print(f"  {d[:50]:<50} {a.skor:>4} {b.skor:>4}  {a.frasa[:30]}")

    if args.csv:
        out = Path(args.csv)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(
                ["domain", "frasa", "target_penyaring",
                 "model_a", "skor_a", "kemiripan_a", "target_a",
                 "model_b", "skor_b", "kemiripan_b", "target_b", "selisih"]
            )
            for d, a, b in zip(domains, va, vb):
                w.writerow(
                    [d, a.frasa, target_asli[d] or "",
                     args.model_a, a.skor, round(a.kemiripan, 4), a.target_id,
                     args.model_b, b.skor, round(b.kemiripan, 4), b.target_id,
                     a.skor - b.skor]
                )
        print(f"\nCSV ditulis: {out}")


if __name__ == "__main__":
    main()
