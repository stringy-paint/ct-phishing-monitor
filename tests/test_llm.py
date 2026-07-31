"""Uji lapisan adaptor model bahasa: validasi keluaran, cache, prompt."""

import json

import pytest

from src.filter.candidates import Target
from src.llm.base import BELUM_DINILAI, LLMVerdict
from src.llm.context import bangun_konteks
from src.llm.prompts import muat_prompt
from src.llm.schema import bersihkan, ekstrak_json_array, parse_verdicts
from src.scorers.llm_scorer import bangun_prompt

TARGETS = [
    Target("tokopedia", "Tokopedia", ("tokopedia.com",), ("tokopedia",), "lokapasar"),
    Target("shopee-indonesia", "Shopee Indonesia", ("shopee.co.id",), ("shopee",), "lokapasar"),
    Target("blibli", "Blibli", ("blibli.com",), ("blibli",), "lokapasar"),
    Target("lazada-indonesia", "Lazada", ("lazada.co.id",), ("lazada",), "lokapasar"),
    Target("bank-rakyat-indonesia", "Bank Rakyat Indonesia", ("bri.co.id",), ("bri",), "perbankan"),
    Target("bank-central-asia", "Bank Central Asia", ("bca.co.id",), ("bca",), "perbankan"),
]


# --------------------------- pembersihan keluaran ---------------------------


def test_buang_blok_think():
    teks = '<think>hmm saya pikir dulu</think>[{"domain":"a.com","skor":10}]'
    assert "<think>" not in bersihkan(teks)
    assert parse_verdicts(teks)[0].skor == 10


def test_buang_blok_think_tanpa_penutup():
    teks = '[{"domain":"a.com","skor":5}]\n<think>masih mikir'
    assert parse_verdicts(teks)[0].skor == 5


def test_buang_pagar_kode():
    teks = '```json\n[{"domain":"a.com","skor":42}]\n```'
    assert parse_verdicts(teks)[0].skor == 42


def test_abaikan_kalimat_pengantar():
    teks = 'Tentu! Berikut hasilnya:\n[{"domain":"a.com","skor":77,"alasan":"x"}]\nSemoga membantu.'
    assert parse_verdicts(teks)[0].skor == 77


def test_objek_tunggal_dibungkus_jadi_array():
    assert parse_verdicts('{"domain":"a.com","skor":8}')[0].domain == "a.com"


def test_skor_berupa_string_dinormalkan():
    assert parse_verdicts('[{"domain":"a.com","skor":"65"}]')[0].skor == 65


def test_institusi_kosong_jadi_none():
    v = parse_verdicts('[{"domain":"a.com","skor":0,"institusi":"null"}]')[0]
    assert v.institusi is None


def test_skor_di_luar_rentang_ditolak():
    with pytest.raises(ValueError):
        parse_verdicts('[{"domain":"a.com","skor":150}]')


def test_json_rusak_melempar():
    with pytest.raises(ValueError):
        parse_verdicts("maaf saya tidak bisa membantu")


def test_entri_rusak_dilewati_yang_sah_diambil():
    teks = '[{"domain":"a.com","skor":10},{"tanpa":"domain"},{"domain":"b.com","skor":20}]'
    hasil = parse_verdicts(teks)
    assert [v.domain for v in hasil] == ["a.com", "b.com"]


def test_array_bersarang_dipotong_seimbang():
    teks = '[{"domain":"a.com","skor":1,"alasan":"lihat [ini]"}] lalu teks lain [1,2]'
    assert len(parse_verdicts(teks)) == 1


# ------------------------------- konteks target -------------------------------


def test_konteks_hanya_memuat_target_relevan_dan_pembanding():
    konteks = bangun_konteks(TARGETS, ["tokopedia"])
    assert "tokopedia.com" in konteks
    # Pembanding dari kategori yang sama ikut, tetapi perbankan tidak.
    assert "shopee.co.id" in konteks
    assert "bri.co.id" not in konteks


def test_konteks_deterministik():
    a = bangun_konteks(TARGETS, ["tokopedia"])
    b = bangun_konteks(TARGETS, ["tokopedia"])
    assert a == b


def test_konteks_tanpa_target_tetap_menghasilkan_teks():
    assert bangun_konteks(TARGETS, [None]).strip()


# ---------------------------------- prompt ----------------------------------


def test_prompt_v1_memuat_definisi_skor_dan_aturan_domain_resmi():
    p = muat_prompt("v1")
    assert "71-100" in p and "MENYARU" in p
    assert "tokopedia.com" in p and "skor 0" in p


def test_prompt_versi_tidak_ada_melempar():
    with pytest.raises(FileNotFoundError):
        muat_prompt("versi-tidak-ada")


def test_bangun_prompt_menyisipkan_domain_dan_konteks():
    p = bangun_prompt("v1", TARGETS, [("bri-palsu.top", "bank-rakyat-indonesia")])
    assert "- bri-palsu.top" in p
    assert "bri.co.id" in p
    assert "{" in p  # contoh format JSON tetap utuh setelah .format()
    assert '"domain"' in p


# ----------------------------------- cache -----------------------------------


def _verdict(domain, skor=50, provider="p", model="m", prompt="v1"):
    return LLMVerdict(
        skor=skor,
        institusi_tertuju="BRI",
        alasan="uji",
        provider=provider,
        model_id=model,
        prompt_version=prompt,
        latency_ms=123,
        prompt_tokens=10,
        completion_tokens=5,
        domain=domain,
    )


@pytest.fixture
def session(tmp_path):
    from src.db import create_session_factory

    sf = create_session_factory(f"sqlite:///{tmp_path/'t.sqlite3'}")
    with sf() as s:
        yield s


def test_cache_pulang_pergi(session):
    from src.llm import cache

    cache.simpan(session, [_verdict("bri-palsu.top", 80)])
    session.commit()
    hasil = cache.ambil(
        session, provider="p", model_id="m", prompt_version="v1",
        domains=["bri-palsu.top"],
    )
    assert hasil["bri-palsu.top"].skor == 80


def test_ganti_model_membatalkan_cache(session):
    from src.llm import cache

    cache.simpan(session, [_verdict("bri-palsu.top", 80, model="model-lama")])
    session.commit()
    hasil = cache.ambil(
        session, provider="p", model_id="model-baru", prompt_version="v1",
        domains=["bri-palsu.top"],
    )
    assert hasil == {}, "mengganti model WAJIB membatalkan cache lama"


def test_naikkan_versi_prompt_membatalkan_cache(session):
    from src.llm import cache

    cache.simpan(session, [_verdict("bri-palsu.top", 80, prompt="v1")])
    session.commit()
    hasil = cache.ambil(
        session, provider="p", model_id="m", prompt_version="v2",
        domains=["bri-palsu.top"],
    )
    assert hasil == {}, "menaikkan versi prompt WAJIB membatalkan cache lama"


def test_ganti_provider_membatalkan_cache(session):
    from src.llm import cache

    cache.simpan(session, [_verdict("x.top", 80, provider="lokal")])
    session.commit()
    assert cache.ambil(
        session, provider="kampus", model_id="m", prompt_version="v1", domains=["x.top"]
    ) == {}


def test_belum_dinilai_tidak_masuk_cache(session):
    from src.llm import cache

    n = cache.simpan(session, [_verdict("gagal.top", BELUM_DINILAI)])
    session.commit()
    assert n == 0
    assert cache.ambil(
        session, provider="p", model_id="m", prompt_version="v1", domains=["gagal.top"]
    ) == {}
