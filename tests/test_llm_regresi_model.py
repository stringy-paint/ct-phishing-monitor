"""Uji regresi terhadap model SUNGGUHAN (bukan tiruan).

Kasus dan angka acuan berasal dari uji manual peneliti dengan prompt v1.
Yang diuji bukan angka persisnya (model generatif tidak deterministik penuh)
melainkan **kelas keputusannya** — terutama bahwa domain resmi bernilai 0.
Regresi inilah yang menangkap kembalinya bug prompt ambigu yang dulu memberi
``tokopedia.com`` skor 90.

Dilewati otomatis bila penyedia tidak dapat dihubungi, agar rangkaian uji
tetap hijau di mesin tanpa Ollama:

    pytest -m llm          # jalankan hanya uji ini
    pytest -m "not llm"    # lewati
"""

from __future__ import annotations

import pytest

from src.config import get_settings
from src.filter.candidates import load_targets
from src.llm.adapters import buat_provider
from src.scorers.llm_scorer import score_candidates

pytestmark = pytest.mark.llm

# (domain, skor acuan uji manual, batas bawah, batas atas yang diterima)
KASUS = [
    ("bni-verifikasi-akun.com", 71, 41, 100),
    ("masuk-brimo.online", 65, 41, 100),
    ("tokopedia.com", 0, 0, 10),
    ("layanan-nasabah-digital.net", 78, 41, 100),
]

TARGET_IDS = {
    "bni-verifikasi-akun.com": "bank-negara-indonesia",
    "masuk-brimo.online": "bank-rakyat-indonesia",
    "tokopedia.com": "tokopedia",
    "layanan-nasabah-digital.net": None,
}


@pytest.fixture(scope="module")
def provider():
    return buat_provider()


@pytest.fixture(scope="module")
async def hasil(provider):
    if not await provider.health_check():
        pytest.skip("penyedia model bahasa tidak dapat dihubungi")
    settings = get_settings()
    targets = load_targets(settings.targets_path)
    kandidat = [(d, TARGET_IDS[d]) for d, _, _, _ in KASUS]
    verdicts, _stats = await score_candidates(
        provider,
        targets,
        kandidat,
        prompt_version=settings.prompt_version,
        batch_size=settings.llm_batch_size,
        max_concurrency=1,
    )
    return {v.domain: v for v in verdicts}


@pytest.mark.parametrize("domain,acuan,bawah,atas", KASUS)
async def test_skor_dalam_kelas_yang_benar(hasil, domain, acuan, bawah, atas):
    v = hasil[domain]
    assert v.dinilai, f"{domain} tidak berhasil dinilai: {v.alasan}"
    assert bawah <= v.skor <= atas, (
        f"{domain}: skor {v.skor} di luar rentang yang diterima "
        f"[{bawah}, {atas}] (acuan uji manual: {acuan}); alasan model: {v.alasan}"
    )


async def test_domain_resmi_wajib_nol(hasil):
    """Regresi bug prompt ambigu: tokopedia.com pernah dapat 90."""
    v = hasil["tokopedia.com"]
    assert v.skor <= 10, (
        f"tokopedia.com adalah domain RESMI tetapi diberi skor {v.skor}. "
        "Prompt kembali ambigu — periksa src/llm/prompts/."
    )


async def test_metadata_identitas_terisi(hasil):
    for v in hasil.values():
        assert v.provider and v.model_id and v.prompt_version
        assert v.latency_ms > 0
