"""Ukur rentang kerja kemiripan sebuah model embedding.

    python -m src.scorers.calibrate_embedding --model intfloat/multilingual-e5-large

Mengapa perlu: rentang kemiripan tiap model sangat berbeda. Diukur atas
kandidat nyata dari log CT, ``paraphrase-multilingual-MiniLM-L12-v2``
menyebar di 0,28-1,00 sedangkan ``multilingual-e5-large`` hanya di 0,79-0,92.
Memakai jendela normalisasi yang sama untuk keduanya membuat skor e5 menumpuk
di batas atas (median 99, seluruh kandidat >= 71) sehingga resolusi peringkat
hilang dan kurva presisi-recall tidak bermakna.

Perintah ini mencetak konstanta yang tinggal disalin ke ``KALIBRASI`` di
``src/scorers/embedding.py``. Lantai = persentil ke-5, langit = persentil
ke-99 dari kemiripan tertinggi tiap kandidat.
"""

from __future__ import annotations

import argparse

from sqlalchemy import select

from src.config import get_settings
from src.db import Domain, create_session_factory
from src.filter.candidates import load_targets
from src.scorers.embedding import KALIBRASI, EmbeddingScorer, normalisasi

LANTAI_PERSENTIL = 5
LANGIT_PERSENTIL = 99


def main() -> None:
    p = argparse.ArgumentParser(description="Kalibrasi rentang model embedding")
    p.add_argument("--model", help="timpa EMBEDDING_MODEL")
    p.add_argument("--limit", type=int, default=800)
    args = p.parse_args()

    settings = get_settings()
    model_name = args.model or settings.embedding_model
    sf = create_session_factory(settings.db_url)
    targets = load_targets(settings.targets_path)

    with sf() as s:
        domains = [
            d
            for (d,) in s.execute(
                select(Domain.domain)
                .where(Domain.is_candidate.is_(True))
                .order_by(Domain.id)
                .limit(args.limit)
            ).all()
        ]
    if not domains:
        print("Belum ada kandidat untuk dikalibrasi.")
        return

    scorer = EmbeddingScorer(
        targets, model_name, settings.embedding_cache_dir,
        settings.embedding_backend or None,
    )
    verdicts = scorer.score_batch(domains)
    sim = sorted(v.kemiripan for v in verdicts)
    n = len(sim)

    def persentil(q: int) -> float:
        return sim[min(n - 1, int(n * q / 100))]

    lantai = round(persentil(LANTAI_PERSENTIL), 2)
    langit = round(persentil(LANGIT_PERSENTIL), 2)
    if langit <= lantai:
        langit = round(lantai + 0.05, 2)

    print(f"\nModel   : {model_name}")
    print(f"Backend : {scorer.backend_name}")
    print(f"Sampel  : {n} kandidat\n")
    print("Sebaran kemiripan kosinus tertinggi:")
    for q in (1, 5, 10, 25, 50, 75, 90, 95, 99):
        print(f"  p{q:<3} = {persentil(q):.4f}")
    print(f"  min  = {sim[0]:.4f}   maks = {sim[-1]:.4f}")

    lama = KALIBRASI.get(model_name)
    print(f"\nKalibrasi terpakai saat ini : {lama if lama else '(bawaan — belum dikalibrasi)'}")
    print(f"Kalibrasi usulan            : ({lantai}, {langit})")

    # Perlihatkan dampaknya terhadap sebaran skor.
    for judul, (lo, hi) in [
        ("terpakai", (scorer.lantai, scorer.langit)),
        ("usulan", (lantai, langit)),
    ]:
        skor = sorted(normalisasi(v.kemiripan, lo, hi) for v in verdicts)
        jenuh = sum(1 for x in skor if x == 100)
        nol = sum(1 for x in skor if x == 0)
        print(
            f"  {judul:9s} -> median {skor[n//2]:>3}, "
            f"skor 100: {jenuh:>4} ({100*jenuh/n:.1f}%), "
            f"skor 0: {nol:>4} ({100*nol/n:.1f}%)"
        )

    print(
        f'\nSalin ke KALIBRASI di src/scorers/embedding.py:\n'
        f'    "{model_name}": ({lantai}, {langit}),'
    )


if __name__ == "__main__":
    main()
