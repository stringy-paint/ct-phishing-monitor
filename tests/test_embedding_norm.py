"""Uji normalisasi & kalibrasi Penilai B (tanpa memuat model)."""

import pytest

from src.scorers.embedding import (
    KALIBRASI,
    KALIBRASI_BAWAAN,
    EmbeddingVerdict,
    kalibrasi_untuk,
    normalisasi,
)

MINILM = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
E5 = "intfloat/multilingual-e5-large"


def test_normalisasi_batas():
    assert normalisasi(0.38, 0.38, 1.00) == 0
    assert normalisasi(1.00, 0.38, 1.00) == 100
    assert normalisasi(0.10, 0.38, 1.00) == 0  # di bawah lantai -> dijepit
    assert normalisasi(1.50, 0.38, 1.00) == 100  # di atas langit -> dijepit


def test_normalisasi_linear_di_tengah():
    assert normalisasi(0.69, 0.38, 1.00) == 50


def test_normalisasi_kalibrasi_tidak_sah_melempar():
    with pytest.raises(ValueError):
        normalisasi(0.5, 0.9, 0.9)
    with pytest.raises(ValueError):
        normalisasi(0.5, 0.9, 0.4)


def test_kalibrasi_per_model_berbeda():
    assert kalibrasi_untuk(MINILM) != kalibrasi_untuk(E5)


def test_kalibrasi_model_tak_dikenal_pakai_bawaan():
    assert kalibrasi_untuk("model/entah-apa") == KALIBRASI_BAWAAN


# Jendela tunggal yang dipakai sebelum kalibrasi per model diperkenalkan.
# Diukur atas 400 kandidat CT, jendela ini membuat median skor e5 menjadi 99
# dan SELURUH kandidat >= 71 — resolusi peringkat hilang sama sekali.
JENDELA_LAMA = (0.30, 0.85)

# Persentil nyata kemiripan e5-large atas 400 kandidat CT (p1..p99).
PERSENTIL_E5 = [0.7957, 0.8104, 0.8171, 0.8317, 0.8437, 0.8569, 0.8798, 0.9030, 0.9135]


def test_kalibrasi_e5_tidak_menjenuhkan_skor():
    """Regresi terhadap penjenuhan skor Penilai B."""
    salah = [normalisasi(s, *JENDELA_LAMA) for s in PERSENTIL_E5]
    assert all(x >= 71 for x in salah), "prasyarat uji: jendela lama memang menjenuhkan"

    benar = [normalisasi(s, *kalibrasi_untuk(E5)) for s in PERSENTIL_E5]
    assert min(benar) == 0 and max(benar) == 100
    # Sebarannya harus benar-benar menyebar, bukan menumpuk di ujung.
    assert 20 <= benar[len(benar) // 2] <= 70
    assert len(set(benar)) >= 7, "skor harus punya resolusi peringkat"


def test_kalibrasi_minilm_menyebar():
    persentil_minilm = [0.3461, 0.3761, 0.4131, 0.5207, 0.6601, 0.7779, 0.9260, 1.0, 1.0]
    skor = [normalisasi(s, *kalibrasi_untuk(MINILM)) for s in persentil_minilm]
    assert skor[0] == 0 and skor[-1] == 100
    assert 20 <= skor[4] <= 60


def test_details_menyimpan_kalibrasi_yang_dipakai():
    v = EmbeddingVerdict(
        skor=50, kemiripan=0.69, target_id="x", frasa="f", teks_target="t",
        lantai=0.38, langit=1.00,
    )
    d = v.details()
    assert d["lantai"] == 0.38 and d["langit"] == 1.00
    assert d["kemiripan_kosinus"] == 0.69


def test_semua_model_terkalibrasi_punya_rentang_sah():
    for nama, (lantai, langit) in KALIBRASI.items():
        assert 0.0 <= lantai < langit <= 1.0, nama
