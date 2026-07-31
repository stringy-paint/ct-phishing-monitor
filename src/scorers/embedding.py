"""Penilai B — embedding semantik (spesifikasi bagian 7).

Langkah sesuai spesifikasi:

1. Pecah nama domain jadi token (``src/scorers/tokenize.py``)
2. Rangkai jadi frasa terbaca
3. Hitung embedding
4. Bandingkan dengan embedding daftar target
5. Skor = kemiripan kosinus tertinggi, dinormalisasi ke 0-100

**Normalisasi harus dikalibrasi PER MODEL.** Kemiripan kosinus mentah tidak
boleh langsung dikali 100: pada model multibahasa, dua frasa yang sama sekali
tak berkaitan tetap menghasilkan kemiripan tinggi. Lebih penting lagi, rentang
kerja tiap model sangat berbeda — diukur atas 400 kandidat nyata dari log CT:

===========================================  ==========  ==========  =========
Model                                        p5          p50         p99
===========================================  ==========  ==========  =========
paraphrase-multilingual-MiniLM-L12-v2        0,38        0,66        1,00
intfloat/multilingual-e5-large               0,81        0,84        0,91
===========================================  ==========  ==========  =========

Seluruh rentang e5-large hanya selebar ~0,13. Memakai jendela yang sama untuk
keduanya membuat **100% kandidat e5 mendapat skor >= 71** dan mediannya 99 —
skor menumpuk di batas atas, resolusi peringkat hilang, dan kurva
presisi-recall menjadi tak bermakna. Karena itu tiap model punya konstanta
kalibrasinya sendiri di ``KALIBRASI``, hasil pengukuran empiris (lihat
``python -m src.scorers.calibrate_embedding``).

Kemiripan mentah **tetap disimpan** di ``details_json`` bersama konstanta yang
dipakai, sehingga Bab V dapat mengulang kalibrasi tanpa menghitung ulang
embedding.

Daftar target hanya puluhan entri, jadi cukup ``numpy`` — tidak perlu FAISS.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

from src.filter.candidates import Target
from src.scorers.tokenize import bangun_kosakata, domain_ke_frasa

logger = logging.getLogger("scorer.embedding")

# (lantai, langit) hasil pengukuran empiris atas 400 kandidat nyata:
# lantai = persentil ke-5, langit = persentil ke-99 dari kemiripan tertinggi.
KALIBRASI: dict[str, tuple[float, float]] = {
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2": (0.38, 1.00),
    "sentence-transformers/paraphrase-multilingual-mpnet-base-v2": (0.30, 1.00),
    "intfloat/multilingual-e5-large": (0.81, 0.91),
}
# Dipakai bila model belum dikalibrasi — jalankan calibrate_embedding dulu.
KALIBRASI_BAWAAN = (0.30, 0.90)

# Model e5 mensyaratkan awalan peran pada tiap teks.
PREFIKS_E5_KUERI = "query: "
PREFIKS_E5_DOKUMEN = "passage: "


@dataclass
class EmbeddingVerdict:
    skor: int
    kemiripan: float
    target_id: str | None
    frasa: str
    teks_target: str
    lantai: float = KALIBRASI_BAWAAN[0]
    langit: float = KALIBRASI_BAWAAN[1]
    peringkat: list[tuple[str, float]] = field(default_factory=list)

    def details(self) -> dict:
        return {
            "kemiripan_kosinus": round(self.kemiripan, 4),
            "frasa": self.frasa,
            "target_terdekat": self.target_id,
            "teks_target": self.teks_target,
            "lantai": self.lantai,
            "langit": self.langit,
            "tiga_teratas": [
                {"target_id": t, "kemiripan": round(s, 4)} for t, s in self.peringkat[:3]
            ],
        }


def kalibrasi_untuk(model_name: str) -> tuple[float, float]:
    return KALIBRASI.get(model_name, KALIBRASI_BAWAAN)


def normalisasi(kemiripan: float, lantai: float, langit: float) -> int:
    if langit <= lantai:
        raise ValueError(f"kalibrasi tidak sah: lantai={lantai} langit={langit}")
    skala = (kemiripan - lantai) / (langit - lantai)
    return int(round(max(0.0, min(1.0, skala)) * 100))


class EmbeddingScorer:
    def __init__(
        self,
        targets: list[Target],
        model_name: str,
        cache_dir: str | None = None,
        backend: str | None = None,
    ):
        from src.scorers.embedding_backend import buat_backend

        self.model_name = model_name
        self._e5 = "e5" in model_name.lower()
        logger.info("Memuat model embedding %s ...", model_name)
        self._backend = buat_backend(model_name, cache_dir, backend)
        self.backend_name = self._backend.nama
        self.lantai, self.langit = kalibrasi_untuk(model_name)
        if model_name not in KALIBRASI:
            logger.warning(
                "Model %s belum dikalibrasi; memakai bawaan (%.2f, %.2f). "
                "Jalankan: python -m src.scorers.calibrate_embedding --model %s",
                model_name, self.lantai, self.langit, model_name,
            )
        self._kosakata = bangun_kosakata(targets)

        # Setiap target diwakili beberapa teks (nama kanonik + alias + SLD);
        # kemiripan tertinggi di antaranya yang dipakai.
        self._teks: list[str] = []
        self._pemilik: list[str] = []
        for t in targets:
            varian = {t.nama_kanonik}
            varian.update(a for a in t.alias if len(a) >= 3)
            for d in t.domain_sah:
                varian.add(domain_ke_frasa(d, self._kosakata))
            for v in sorted(varian):
                if not v.strip():
                    continue
                self._teks.append(v)
                self._pemilik.append(t.target_id)

        vektor = self._encode(self._teks, dokumen=True)
        self._matriks = vektor  # sudah ternormalisasi L2

    def _encode(self, teks: list[str], *, dokumen: bool) -> np.ndarray:
        if self._e5:
            prefiks = PREFIKS_E5_DOKUMEN if dokumen else PREFIKS_E5_KUERI
            teks = [prefiks + t for t in teks]
        return self._backend.encode(teks)

    def frasa(self, domain: str) -> str:
        return domain_ke_frasa(domain, self._kosakata)

    def score_batch(self, domains: list[str]) -> list[EmbeddingVerdict]:
        frasa = [self.frasa(d) or d for d in domains]
        vektor = self._encode(frasa, dokumen=False)
        # Vektor ternormalisasi -> perkalian titik = kemiripan kosinus.
        kemiripan = vektor @ self._matriks.T

        hasil: list[EmbeddingVerdict] = []
        for i, domain in enumerate(domains):
            baris = kemiripan[i]
            terbaik = int(np.argmax(baris))
            skor_tertinggi = float(baris[terbaik])

            # Peringkat per target (ambil maksimum antar-varian teksnya).
            per_target: dict[str, float] = {}
            for j, pemilik in enumerate(self._pemilik):
                nilai = float(baris[j])
                if nilai > per_target.get(pemilik, -1.0):
                    per_target[pemilik] = nilai
            peringkat = sorted(per_target.items(), key=lambda kv: kv[1], reverse=True)

            hasil.append(
                EmbeddingVerdict(
                    skor=normalisasi(skor_tertinggi, self.lantai, self.langit),
                    kemiripan=skor_tertinggi,
                    target_id=self._pemilik[terbaik],
                    frasa=frasa[i],
                    teks_target=self._teks[terbaik],
                    lantai=self.lantai,
                    langit=self.langit,
                    peringkat=peringkat,
                )
            )
        return hasil
