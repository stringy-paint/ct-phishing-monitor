"""Penilaian ulang dengan penyedia atau model berbeda (spesifikasi bagian 4.5).

    python -m src.llm.rescore --provider openai_compatible --model <nama-model>

Hasil disimpan berdampingan dengan hasil model sebelumnya — kunci baris skor
memuat ``(provider, model_id, prompt_version)``. Karena cache juga berkunci
identitas yang sama, model baru tidak akan pernah memakai hasil model lama.

Perintah ini memungkinkan perbandingan antar-model tanpa mengulang
pengumpulan data.
"""

from __future__ import annotations

import argparse
import asyncio
import logging

from src.scorers.run_llm import main_async, tambah_argumen


def main() -> None:
    p = argparse.ArgumentParser(
        description="Nilai ulang kandidat dengan penyedia/model lain"
    )
    tambah_argumen(p)
    args = p.parse_args()
    logging.basicConfig(level="INFO", format="%(message)s")
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
