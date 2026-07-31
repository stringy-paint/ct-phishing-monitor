"""Uji Penilai A — aturan berbobot (spesifikasi bagian 7)."""

from datetime import datetime, timedelta, timezone

import pytest

from src.filter.candidates import Target
from src.scorers.rule import BOBOT, CertContext, RuleScorer


@pytest.fixture(scope="module")
def scorer() -> RuleScorer:
    return RuleScorer(
        [
            Target(
                target_id="bank-rakyat-indonesia",
                nama_kanonik="Bank Rakyat Indonesia",
                domain_sah=("bri.co.id",),
                alias=("bri", "brimo"),
                kategori="perbankan",
            ),
            Target(
                target_id="tokopedia",
                nama_kanonik="Tokopedia",
                domain_sah=("tokopedia.com",),
                alias=("tokopedia",),
                kategori="lokapasar",
            ),
        ]
    )


def nama_sinyal(verdict) -> set[str]:
    return {s.nama for s in verdict.signals}


def test_merek_di_subdomain(scorer):
    v = scorer.score("bri.verifikasi-akun.com", target_id="bank-rakyat-indonesia")
    assert "merek_di_subdomain" in nama_sinyal(v)


def test_merek_di_domain_utama_tidak_menyalakan_sinyal_subdomain(scorer):
    v = scorer.score("brimo-login.com", target_id="bank-rakyat-indonesia")
    assert "merek_di_subdomain" not in nama_sinyal(v)


def test_kata_tempelan(scorer):
    v = scorer.score("brimo-login.xyz", target_id="bank-rakyat-indonesia")
    assert "kata_tempelan" in nama_sinyal(v)
    v2 = scorer.score("verifikasi.bri.contoh.com", target_id="bank-rakyat-indonesia")
    assert "kata_tempelan" in nama_sinyal(v2)


def test_kata_tempelan_tidak_menyala_pada_kata_lain(scorer):
    # "mobilexyz" bukan "mobile" berdiri sendiri
    v = scorer.score("mobilexyzstore.com")
    assert "kata_tempelan" not in nama_sinyal(v)


def test_jarak_edit(scorer):
    v = scorer.score("tokopedla.com", target_id="tokopedia")
    assert "jarak_edit" in nama_sinyal(v)


def test_homoglyph_cyrillic(scorer):
    # 'і' Cyrillic menggantikan 'i' Latin
    v = scorer.score("brі.co.id")
    assert "homoglyph" in nama_sinyal(v)


def test_domain_ascii_murni_tanpa_homoglyph(scorer):
    v = scorer.score("bri-login.com")
    assert "homoglyph" not in nama_sinyal(v)


def test_tld_tidak_lazim(scorer):
    assert "tld_tidak_lazim" in nama_sinyal(scorer.score("bri-masuk.top"))
    assert "tld_tidak_lazim" not in nama_sinyal(scorer.score("contoh.co.id"))
    assert "tld_tidak_lazim" not in nama_sinyal(scorer.score("contoh.com"))


def test_penerbit_gratis(scorer):
    v = scorer.score(
        "bri-login.xyz",
        cert=CertContext(issuer="C=US,O=Let's Encrypt,CN=R11"),
    )
    assert "penerbit_gratis" in nama_sinyal(v)


def test_masa_berlaku_pendek(scorer):
    now = datetime(2026, 7, 1, tzinfo=timezone.utc)
    v = scorer.score(
        "bri-login.xyz",
        cert=CertContext(not_before=now, not_after=now + timedelta(days=7)),
    )
    assert "masa_berlaku_pendek" in nama_sinyal(v)
    v2 = scorer.score(
        "bri-login.xyz",
        cert=CertContext(not_before=now, not_after=now + timedelta(days=90)),
    )
    assert "masa_berlaku_pendek" not in nama_sinyal(v2)


def test_subdomain_dalam(scorer):
    v = scorer.score("a.b.c.d.contoh.com")
    assert "subdomain_dalam" in nama_sinyal(v)
    assert "subdomain_dalam" not in nama_sinyal(scorer.score("a.b.contoh.com"))


def test_skor_dibatasi_100_tapi_mentah_disimpan(scorer):
    now = datetime(2026, 7, 1, tzinfo=timezone.utc)
    # merek di subdomain (30) + kata tempelan (20) + homoglyph (25) +
    # TLD tidak lazim (15) + penerbit gratis (10) + masa pendek (5) +
    # subdomain dalam (10) = 115 mentah, dibatasi jadi 100.
    v = scorer.score(
        "login.tokopedia.akun.mobіle.tokopedla.top",
        target_id="tokopedia",
        cert=CertContext(
            issuer="Let's Encrypt", not_before=now, not_after=now + timedelta(days=3)
        ),
    )
    assert v.skor == 100
    assert v.skor_mentah > 100
    assert v.details()["bobot_maks"] == sum(BOBOT.values())


def test_details_menyimpan_daftar_sinyal(scorer):
    v = scorer.score("brimo-login.top", target_id="bank-rakyat-indonesia")
    d = v.details()
    assert d["sinyal"], "daftar sinyal wajib tersimpan, bukan hanya skor"
    assert all({"nama", "bobot", "bukti"} <= set(x) for x in d["sinyal"])


def test_domain_netral_skor_rendah(scorer):
    v = scorer.score("contoh-biasa.co.id")
    assert v.skor == 0
