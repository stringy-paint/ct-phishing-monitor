"""Backend penghitung embedding yang dapat ditukar.

Spesifikasi bagian 5 menyebut ``sentence-transformers``. Di mesin penelitian
ini, memuatnya **gagal karena kebijakan keamanan Windows**, bukan karena
kesalahan kode:

    OSError: [WinError 4551] An Application Control policy has blocked this
    file. Error loading ...\\torch\\lib\\torch_python.dll

Windows Application Control (Smart App Control) memblokir DLL PyTorch yang
tidak bertanda tangan tepercaya. Mematikannya adalah perubahan keamanan
tingkat sistem yang tidak sepadan untuk keperluan ini — dan pada Windows 11
menyalakannya kembali menuntut pemasangan ulang.

Karena itu disediakan dua backend dengan antarmuka sama:

* ``sentence_transformers`` — dipakai bila dapat dimuat (mesin lain, server
  kampus, Linux).
* ``fastembed`` — ONNX Runtime (bertanda tangan Microsoft, lolos kebijakan),
  menjalankan bobot model yang **sama persis** dari HuggingFace.

Keduanya menghasilkan vektor dari checkpoint yang identik, sehingga hasil
penelitian tetap dapat direplikasi di lingkungan mana pun; yang berbeda hanya
mesin inferensinya. ``EMBEDDING_BACKEND`` di ``.env`` dapat memaksa salah satu.
"""

from __future__ import annotations

import logging
from typing import Protocol

import numpy as np

logger = logging.getLogger("scorer.embedding")


class EmbeddingBackend(Protocol):
    nama: str

    def encode(self, teks: list[str]) -> np.ndarray:
        """Vektor ternormalisasi L2, bentuk (len(teks), dim)."""
        ...


def _normalisasi(v: np.ndarray) -> np.ndarray:
    norma = np.linalg.norm(v, axis=1, keepdims=True)
    norma[norma == 0] = 1.0
    return v / norma


class SentenceTransformersBackend:
    nama = "sentence_transformers"

    def __init__(self, model_name: str, cache_dir: str | None) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name, cache_folder=cache_dir, device="cpu")

    def encode(self, teks: list[str]) -> np.ndarray:
        return self._model.encode(
            teks,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )


class FastEmbedBackend:
    nama = "fastembed"

    def __init__(self, model_name: str, cache_dir: str | None) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(model_name=model_name, cache_dir=cache_dir)

    def encode(self, teks: list[str]) -> np.ndarray:
        return _normalisasi(np.array(list(self._model.embed(teks)), dtype=np.float32))


def buat_backend(
    model_name: str, cache_dir: str | None, paksa: str | None = None
) -> EmbeddingBackend:
    urutan = [paksa] if paksa else ["sentence_transformers", "fastembed"]
    galat: list[str] = []
    for nama in urutan:
        try:
            if nama == "sentence_transformers":
                backend = SentenceTransformersBackend(model_name, cache_dir)
            elif nama == "fastembed":
                backend = FastEmbedBackend(model_name, cache_dir)
            else:
                raise ValueError(f"backend tidak dikenal: {nama!r}")
            logger.info("Backend embedding: %s (%s)", backend.nama, model_name)
            return backend
        except Exception as exc:
            galat.append(f"{nama}: {type(exc).__name__}: {str(exc)[:160]}")
            logger.info("Backend %s tidak dapat dipakai — %s", nama, galat[-1])
    raise RuntimeError(
        "Tidak ada backend embedding yang dapat dimuat.\n  " + "\n  ".join(galat)
    )
