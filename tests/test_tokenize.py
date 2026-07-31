"""Uji pemecahan domain menjadi frasa (Penilai B, langkah 1-2)."""

import pytest

from src.filter.candidates import Target
from src.scorers.tokenize import bangun_kosakata, domain_ke_frasa

TARGETS = [
    Target("bank-rakyat-indonesia", "Bank Rakyat Indonesia", ("bri.co.id",),
           ("bri", "brimo"), "perbankan"),
    Target("tokopedia", "Tokopedia", ("tokopedia.com",), ("tokopedia",), "lokapasar"),
    Target("dana", "DANA", ("dana.id",), ("dana",), "dompet digital"),
]


@pytest.fixture(scope="module")
def kosakata():
    return bangun_kosakata(TARGETS)


def test_buang_akhiran_publik(kosakata):
    assert "co" not in domain_ke_frasa("brimo.co.id", kosakata).split()
    assert "id" not in domain_ke_frasa("brimo.co.id", kosakata).split()


def test_pisah_pada_tanda_hubung(kosakata):
    assert domain_ke_frasa("masuk-brimo.online", kosakata) == "masuk brimo"


def test_pisah_pada_batas_angka(kosakata):
    assert domain_ke_frasa("brimo2024.xyz", kosakata) == "brimo"


def test_pisah_kata_menempel(kosakata):
    assert domain_ke_frasa("masukbrimo.top", kosakata) == "masuk brimo"


def test_buang_label_infrastruktur(kosakata):
    frasa = domain_ke_frasa("www.api.tokopedia-masuk.com", kosakata)
    assert "www" not in frasa and "api" not in frasa
    assert "tokopedia" in frasa and "masuk" in frasa


def test_subdomain_ikut_diperhitungkan(kosakata):
    frasa = domain_ke_frasa("verifikasi.bri.contoh-lain.com", kosakata)
    assert "verifikasi" in frasa and "bri" in frasa


def test_angka_murni_dibuang(kosakata):
    assert domain_ke_frasa("dana-88.top", kosakata) == "dana"


def test_domain_tanpa_makna_tetap_menghasilkan_sesuatu(kosakata):
    assert domain_ke_frasa("qwzxvb.com", kosakata) == "qwzxvb"


def test_kosakata_terurut_menurun(kosakata):
    panjang = [len(k) for k in kosakata]
    assert panjang == sorted(panjang, reverse=True)
