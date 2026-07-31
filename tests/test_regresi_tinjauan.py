"""Regresi untuk cacat yang ditemukan tinjauan adversarial Blok 0-6.

Setiap uji di sini pernah GAGAL pada kode sebelumnya. Jangan dihapus.
"""

import base64
from datetime import timedelta

import httpx
import pytest

from src.blacklist.sources import gsb_full_hash, lookup_gsb
from src.db import LogPosition, Store, create_session_factory, utcnow
from src.ethics import create_client
from src.filter.candidates import CandidateFilter, Target, decode_punycode
from src.filter.random_labels import looks_machine_generated
from src.scorers.rule import CertContext, RuleScorer

TARGETS = [
    Target("bank-central-asia", "Bank Central Asia", ("bca.co.id", "klikbca.com"),
           ("bca", "klikbca"), "perbankan"),
    Target("bank-rakyat-indonesia", "Bank Rakyat Indonesia", ("bri.co.id",),
           ("bri", "brimo"), "perbankan"),
    Target("institut-teknologi-bandung", "Institut Teknologi Bandung", ("itb.ac.id",),
           ("itb",), "perguruan tinggi"),
    Target("dana", "DANA", ("dana.id",), ("dana",), "dompet digital"),
]


@pytest.fixture(scope="module")
def filt():
    return CandidateFilter(TARGETS)


@pytest.fixture(scope="module")
def scorer():
    return RuleScorer(TARGETS)


# --- 1. Cooldown tersimpan mematikan ingest saat restart (naive vs aware) ---


async def test_cooldown_dibaca_sebagai_sadar_zona(tmp_path):
    sf = create_session_factory(f"sqlite:///{tmp_path/'t.sqlite3'}")
    store = Store(sf)
    await store.set_position("log1", "Log Satu", 100, 200)
    await store.set_throttle("log1", 2, utcnow() + timedelta(seconds=120))

    _, throttle, cooldown = await store.get_log_state("log1")
    assert throttle == 2
    assert cooldown is not None and cooldown.tzinfo is not None
    # Inilah operasi yang dulu melempar TypeError dan mematikan seluruh proses.
    sisa = (cooldown - utcnow()).total_seconds()
    assert 0 < sisa <= 121


async def test_penalti_tersimpan_meski_log_belum_pernah_berhasil(tmp_path):
    """Log yang ditolak sebelum checkpoint pertama tetap harus kena penalti."""
    sf = create_session_factory(f"sqlite:///{tmp_path/'t2.sqlite3'}")
    store = Store(sf)
    await store.set_throttle("belum-pernah", 3, utcnow() + timedelta(seconds=60), "X")

    _, throttle, cooldown = await store.get_log_state("belum-pernah")
    assert throttle == 3 and cooldown is not None


# --- 2. Token dicocokkan pada ekor punycode mentah ---


@pytest.mark.parametrize(
    "domain,asli",
    [
        ("xn--aerft-koc2588bca.ph", "aeroflot.ph"),
        ("xn--superandoadepressao-itb3f.com", "superandoadepressao.com.br"),
        ("xn--oliveirarefrigerao-itb3f.com", "oliveirarefrigeracao.com"),
    ],
)
def test_ekor_punycode_bukan_token_merek(filt, domain, asli):
    """Ekor base36 A-label kerap memuat 'bca'/'itb' secara kebetulan."""
    hasil = filt.match(domain)
    assert not hasil.is_candidate, f"{domain} (aslinya {asli}) -> {hasil.reason}"


def test_punycode_yang_benar_benar_meniru_tetap_tertangkap(filt):
    # 'bсa' dengan с Kiril -> A-label; bentuk terdekode memuat merek.
    unicode_form = "kliкbca-verifikasi.com"  # к Kiril
    assert filt.match(unicode_form).is_candidate


def test_decode_punycode_mengganti_label_gagal():
    hasil = decode_punycode("xn--zzzzzzzz.com")
    assert "xn--" not in hasil


# --- 3. Aturan UUID diterapkan ke seluruh hostname ---


@pytest.mark.parametrize(
    "domain",
    [
        "klikbca-verifikasi.a19db125-d5e7-473a-b258-6c5332bcaa5a.web.core.windows.net",
        "login-bca.550e8400-e29b-41d4-a716-446655440000.workers.dev",
        "brimo-login.f47ac10b-58cc-4372-a567-0e02b2c3d479.pages.dev",
    ],
)
def test_merek_di_luar_uuid_tetap_tertangkap(filt, domain):
    """Pola '<merek>-<kata tempelan>.<uuid>.<penyedia>' lazim di phishing."""
    assert filt.match(domain).is_candidate, domain


def test_token_di_dalam_uuid_tetap_ditolak(filt):
    assert not filt.match("x.a19db125-d5e7-473a-b258-6c5332bca05a.com").is_candidate


def test_looks_machine_generated_hanya_untuk_token_di_dalam_uuid():
    h = "klikbca-verifikasi.a19db125-d5e7-473a-b258-6c5332bcaa5a.net"
    i = h.index("bca")  # di dalam 'klikbca' — ditulis manusia
    assert not looks_machine_generated(h, i, i + 3)


# --- 4. Penilai A tidak mendekode punycode ---


def test_penilai_a_menilai_bentuk_terdekode(scorer):
    """Bentuk yang tersimpan di DB adalah A-label; sinyal leksikal harus
    tetap menyala meski labelnya ter-punycode."""
    # Huruf 'а' Kiril di dalam label merek -> seluruh label jadi A-label.
    unicode_form = "verifikasi.klikbcа.com"
    a_label = unicode_form.encode("idna").decode("ascii")
    assert a_label.startswith("verifikasi.xn--"), a_label

    v = scorer.score(a_label, target_id="bank-central-asia")
    nama = {s.nama for s in v.signals}
    assert "homoglyph" in nama
    assert "kata_tempelan" in nama

    # Merek 'klikbca' hanya terbaca setelah didekode; tanpa dekode, sinyal
    # jarak edit terhadap klikbca.com tidak akan pernah menyala.
    assert "jarak_edit" in nama, f"sinyal hilang pada bentuk punycode: {nama}"


def test_penilai_a_tld_idn_tetap_terbaca_tidak_lazim(scorer):
    v = scorer.score("xn--2-itb0bcc.xn--80aagchp2cdn.xn--p1ai")
    assert "tld_tidak_lazim" in {s.nama for s in v.signals}


# --- 5 & 6. Google Safe Browsing ---


async def _resolver(host):
    return ["93.184.216.34"]


async def test_gsb_hash_bersama_mengenai_semua_domain(monkeypatch):
    """Apex + www + subdomain menghasilkan ekspresi identik; satu pun tidak
    boleh hilang karena tertimpa."""
    from src.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("GSB_API_KEY", "kunci")
    get_settings.cache_clear()

    full = gsb_full_hash("bca-login.com/")

    def handler(request):
        return httpx.Response(
            200,
            json={
                "fullHashes": [
                    {
                        "fullHash": base64.b64encode(full).decode(),
                        "fullHashDetails": [{"threatType": "SOCIAL_ENGINEERING"}],
                    }
                ]
            },
        )

    async with create_client(
        transport=httpx.MockTransport(handler), resolver=_resolver, rps=1000, burst=1000
    ) as c:
        r = await lookup_gsb(
            c, ["bca-login.com", "www.bca-login.com", "secure.bca-login.com"]
        )

    assert set(r.hits) == {"bca-login.com", "www.bca-login.com", "secure.bca-login.com"}
    get_settings.cache_clear()


async def test_gsb_tidak_mengarang_waktu_pendaftaran(monkeypatch):
    """v5 tidak memberi tahu kapan URL mulai terdaftar; mengisinya dengan
    waktu poll membuat keunggulan waktu ditandai 'eksak' secara palsu."""
    from src.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("GSB_API_KEY", "kunci")
    get_settings.cache_clear()

    full = gsb_full_hash("jahat.top/")

    def handler(request):
        return httpx.Response(
            200,
            json={"fullHashes": [{"fullHash": base64.b64encode(full).decode()}]},
        )

    async with create_client(
        transport=httpx.MockTransport(handler), resolver=_resolver, rps=1000, burst=1000
    ) as c:
        r = await lookup_gsb(c, ["jahat.top"])

    assert r.hits == {"jahat.top": None}
    get_settings.cache_clear()


def test_gsb_batch_tidak_membuat_uri_raksasa():
    from src.blacklist.sources import GSB_MAX_PREFIXES

    # Tiap awalan menambah ~26 karakter pada query string.
    assert GSB_MAX_PREFIXES * 26 < 8000, "URI berisiko ditolak perantara"


# --- 7. Varian confusable terkunci pada akhiran domain sah ---


def test_confusable_lintas_tld(filt):
    """Penyaru justru jarang memakai akhiran yang sama dengan aslinya."""
    for domain in ("brl.com", "brl.top", "brl.co.id"):
        hasil = filt.match(domain)
        assert hasil.is_candidate, domain
        assert hasil.target_id == "bank-rakyat-indonesia"
