"""Antarmuka penyedia model bahasa (spesifikasi bagian 4.2).

Seluruh sistem hanya mengenal SATU antarmuka. Identitas penyedia, alamat,
kunci, dan nama model tidak muncul di mana pun selain berkas konfigurasi dan
modul adaptor di ``src/llm/adapters/``.

Konsekuensinya, berpindah dari Ollama lokal ke server kampus cukup dengan
mengubah tiga baris ``.env`` — tidak ada kode yang perlu disentuh.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

# Ditandai belum dinilai bila validasi keluaran gagal terus; pipa tetap jalan.
BELUM_DINILAI = -1


@dataclass(frozen=True)
class LLMVerdict:
    skor: int  # 0-100, atau BELUM_DINILAI
    institusi_tertuju: str | None
    alasan: str
    # metadata wajib untuk Bab V — jangan dihilangkan
    provider: str
    model_id: str  # identitas persis, termasuk kuantisasi
    prompt_version: str
    latency_ms: int
    prompt_tokens: int | None
    completion_tokens: int | None
    domain: str = ""

    @property
    def dinilai(self) -> bool:
        return self.skor != BELUM_DINILAI


@runtime_checkable
class LLMProvider(Protocol):
    """Satu-satunya antarmuka yang dikenal sistem di luar lapisan adaptor.

    ``score_batch_prompt`` menerima prompt yang SUDAH dirakit (berversi, plus
    konteks target yang relevan) beserta daftar domainnya. Perakitan prompt
    sengaja berada di luar adaptor supaya versi prompt dan pemilihan konteks
    identik untuk semua penyedia — kalau tiap adaptor merakit prompt sendiri,
    perbandingan antar-model di Bab V tidak lagi membandingkan hal yang sama.
    """

    name: str
    model_id: str
    prompt_version: str

    async def score_batch_prompt(
        self, prompt: str, domains: list[str]
    ) -> list[LLMVerdict]:
        ...

    async def health_check(self) -> bool:
        ...
