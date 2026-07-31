"""Uji penolakan label yang dibangkitkan mesin (positif palsu heksa/UUID)."""

import pytest

from src.filter.candidates import CandidateFilter, Target
from src.filter.random_labels import enclosing_label, looks_machine_generated


@pytest.fixture(scope="module")
def filt() -> CandidateFilter:
    return CandidateFilter(
        [
            Target(
                target_id="bank-central-asia",
                nama_kanonik="Bank Central Asia",
                domain_sah=("bca.co.id", "klikbca.com"),
                alias=("bca", "klikbca"),
                kategori="perbankan",
            ),
            Target(
                target_id="universitas-gadjah-mada",
                nama_kanonik="Universitas Gadjah Mada",
                domain_sah=("ugm.ac.id",),
                alias=("ugm",),
                kategori="perguruan tinggi",
            ),
            Target(
                target_id="bank-rakyat-indonesia",
                nama_kanonik="Bank Rakyat Indonesia",
                domain_sah=("bri.co.id",),
                alias=("bri", "brimo"),
                kategori="perbankan",
            ),
        ]
    )


def test_enclosing_label():
    assert enclosing_label("test-52d83bca.syd.aws.dev", 10) == (5, 13)


# Kasus nyata yang diambil dari arus CT.
KASUS_NYATA = [
    "test-52d83bca.syd.prod.canaries.quickbeam.acm.aws.dev",
    "device-local-a19db125-d5e7-473a-b258-6c5332bca05a.remotewd.com",
    "r1781130840z76ca6bca.dc2.monitor.radiantlock.org",
    "proxy-c3ag2ugm2zck.eu-west-1.rds.amazonaws.com",
    "endpoint.proxy-c3ag2ugm2zck.eu-west-1.rds.amazonaws.com",
]


@pytest.mark.parametrize("domain", KASUS_NYATA)
def test_positif_palsu_nyata_ditolak(filt, domain):
    assert not filt.match(domain).is_candidate, domain


# Pola penyaruan sungguhan harus TETAP tertangkap.
KASUS_ASLI = [
    "bca88.top",
    "m-bca.web.app",
    "bca-mobile.xyz",
    "brimo2024.online",
    "bca2024login.com",
    "klikbca-verifikasi.net",
    "ugm-beasiswa.info",
]


@pytest.mark.parametrize("domain", KASUS_ASLI)
def test_penyaruan_tetap_tertangkap(filt, domain):
    assert filt.match(domain).is_candidate, domain


def test_uuid_ditolak():
    assert looks_machine_generated("x-a19db125-d5e7-473a-b258-6c5332bca05a.com", 30, 33)


def test_hex_murni_panjang_ditolak():
    assert looks_machine_generated("deadbeefbca12345.example.com", 8, 11)


def test_label_pendek_dengan_angka_diterima():
    # "bca88": satu pergantian kelas, label pendek -> bukan pengenal acak
    assert not looks_machine_generated("bca88.top", 0, 3)
