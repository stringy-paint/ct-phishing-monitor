import pytest

from src.filter.candidates import CandidateFilter, Target, load_targets


@pytest.fixture(scope="module")
def filt() -> CandidateFilter:
    targets = [
        Target(
            target_id="bank-rakyat-indonesia",
            nama_kanonik="Bank Rakyat Indonesia",
            domain_sah=("bri.co.id", "bankbri.co.id"),
            alias=("bri", "brimo"),
            kategori="perbankan",
        ),
        Target(
            target_id="dana",
            nama_kanonik="DANA",
            domain_sah=("dana.id",),
            alias=("dana",),
            kategori="dompet digital",
        ),
        Target(
            target_id="bank-danamon",
            nama_kanonik="Bank Danamon",
            domain_sah=("danamon.co.id",),
            alias=("danamon",),
            kategori="perbankan",
        ),
        Target(
            target_id="tokopedia",
            nama_kanonik="Tokopedia",
            domain_sah=("tokopedia.com",),
            alias=("tokopedia", "tokped"),
            kategori="lokapasar",
        ),
        Target(
            target_id="bank-central-asia",
            nama_kanonik="Bank Central Asia",
            domain_sah=("bca.co.id", "klikbca.com"),
            alias=("bca", "klikbca"),
            kategori="perbankan",
        ),
        Target(
            target_id="badan-kepegawaian-negara",
            nama_kanonik="Badan Kepegawaian Negara",
            domain_sah=("bkn.go.id", "sscasn.bkn.go.id"),
            alias=("bkn", "sscasn"),
            kategori="instansi pemerintah",
        ),
    ]
    return CandidateFilter(targets)


def test_domain_sah_bukan_kandidat(filt):
    assert not filt.match("bri.co.id").is_candidate
    assert not filt.match("internetbanking.bri.co.id").is_candidate
    assert not filt.match("www.tokopedia.com").is_candidate


def test_token_di_subdomain(filt):
    r = filt.match("bri.verifikasi-akun.com")
    assert r.is_candidate and r.target_id == "bank-rakyat-indonesia"


def test_token_dengan_kata_tempelan(filt):
    r = filt.match("brimo-login.xyz")
    assert r.is_candidate and r.target_id == "bank-rakyat-indonesia"


def test_batas_token_menolak_kata_lain(filt):
    # "perdana" memuat "dana" tetapi diapit huruf -> bukan kandidat
    assert not filt.match("perdana.co.id").is_candidate
    # "bricolage" memuat "bri" di awal kata namun diikuti huruf
    assert not filt.match("bricolage.fr").is_candidate


def test_digit_sebagai_batas(filt):
    r = filt.match("dana88.top")
    assert r.is_candidate and r.target_id == "dana"


def test_token_terpanjang_menang(filt):
    r = filt.match("danamon-mobile.com")
    assert r.is_candidate and r.target_id == "bank-danamon"


def test_typosquat_sld_pendek_via_confusable(filt):
    # SLD 3 huruf tidak memakai jarak edit (terlalu bising) — varian
    # confusable yang menangkap substitusi khas penyaru.
    r = filt.match("brl.co.id")
    assert r.is_candidate and r.target_id == "bank-rakyat-indonesia"
    assert r.reason.startswith("confusable")


def test_sld_pendek_tidak_menyapu_instansi_lain(filt):
    # bpn.go.id berjarak edit 1 dari bkn.go.id tetapi bukan pola penyaruan.
    assert not filt.match("bpn.go.id").is_candidate


def test_typosquat_label(filt):
    r = filt.match("tokopedla.com")
    assert r.is_candidate and r.target_id == "tokopedia"


def test_wildcard_dinormalkan(filt):
    assert filt.match("*.brimo-update.net").is_candidate


def test_domain_netral_lolos(filt):
    for d in ("google.com", "example.org", "randomshop.co.id", "sedanaharja.id"):
        assert not filt.match(d).is_candidate, d


def test_label_khas_subdomain_ikut_dilindungi(filt):
    # Entri domain_sah berbentuk host: label khas "sscasn" harus masuk basis
    # fuzzy meski SLD-nya ("bkn") terlalu pendek.
    r = filt.match("sscsan.com")
    assert r.is_candidate and r.target_id == "badan-kepegawaian-negara"
    assert filt.match("dukcapii-cek.info").is_candidate is False  # bukan target fixture


def test_token_map_kosong_tidak_crash():
    lone = Target(
        target_id="xy",
        nama_kanonik="XY",
        domain_sah=("xy.co.id",),
        alias=("xy",),  # < 3 huruf -> tak ada token sama sekali
        kategori="perbankan",
    )
    f = CandidateFilter([lone])
    assert not f.match("88bet.com").is_candidate
    assert not f.match("abc123.com").is_candidate


def test_load_targets_menolak_slug_ganda(tmp_path):
    p = tmp_path / "targets.yaml"
    p.write_text(
        "- nama_kanonik: 'Bank ABC'\n  domain_sah: ['abc.co.id']\n"
        "- nama_kanonik: 'BANK abc!'\n  domain_sah: ['abc2.co.id']\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="ganda"):
        load_targets(p)


def test_token_dalam_string_hex_diabaikan(filt):
    # 'bca' di tengah deret hex sertifikat otomatis (dipisah digit) bukan merek
    assert not filt.match(
        "65e64acf0b742c6bca1e0bab4d681811785083320816.amdv.contoh.com"
    ).is_candidate
    # tetapi label pendek campuran seperti bca88 tetap kandidat
    assert filt.match("bca88.top").is_candidate
