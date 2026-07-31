"""Uji dasbor + pelabelan manual lewat TestClient (tanpa menjalankan server).

Regresi penting: Starlette baru mengubah tanda tangan ``TemplateResponse``;
bentuk lama ``TemplateResponse(nama, konteks)`` membuat SELURUH halaman
membalas 500. Uji ini menangkapnya.
"""

import pytest
from fastapi.testclient import TestClient

from src.db import (
    Certificate,
    Domain,
    ManualLabel,
    Score,
    create_session_factory,
    utcnow,
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "api.sqlite3"
    db_url = f"sqlite:///{db_path}"
    sf = create_session_factory(db_url)
    with sf() as s:
        cert = Certificate(
            log_id="L", entry_index=1, seen_at=utcnow(), issuer="Let's Encrypt",
            serial_hash="h1",
        )
        s.add(cert)
        s.flush()
        s.add(
            Domain(
                id=1, domain="bri-palsu.top", first_seen_at=utcnow(),
                certificate_id=cert.id, is_candidate=True,
                matched_target_id="bank-rakyat-indonesia", filter_reason="token:bri",
            )
        )
        s.flush()
        s.add(
            Score(
                domain_id=1, scorer="rule", score=75, computed_at=utcnow(),
                duration_ms=1, provider="", model_id="", prompt_version="",
                details_json='{"skor_mentah":75,"bobot_maks":140,"sinyal":'
                '[{"nama":"kata_tempelan","bobot":20,"bukti":"login"}]}',
            )
        )
        s.commit()

    import src.api.app as app_module
    from src.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("DB_URL", db_url)
    get_settings.cache_clear()
    monkeypatch.setattr(app_module, "_sf", create_session_factory(db_url))

    yield TestClient(app_module.app)
    get_settings.cache_clear()


def test_halaman_utama_dirender(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "bri-palsu.top" in r.text
    assert "75" in r.text


def test_halaman_detail_menampilkan_sinyal(client):
    r = client.get("/domain/1")
    assert r.status_code == 200
    assert "kata_tempelan" in r.text
    assert "skor mentah 75" in r.text


def test_detail_domain_tidak_ada_404(client):
    assert client.get("/domain/9999").status_code == 404


def test_antrian_pelabelan_dirender(client):
    r = client.get("/label")
    assert r.status_code == 200
    assert "bri-palsu.top" in r.text


def test_simpan_label(client):
    r = client.post(
        "/domain/1/label",
        data={"label": "phishing", "reason": "meniru BRI", "kembali": "/domain/1"},
        follow_redirects=False,
    )
    assert r.status_code == 303
    detail = client.get("/domain/1")
    assert "meniru BRI" in detail.text


def test_label_tidak_sah_ditolak(client):
    r = client.post("/domain/1/label", data={"label": "ngawur"})
    assert r.status_code == 400


def test_label_menimpa_bukan_menggandakan(client):
    client.post("/domain/1/label", data={"label": "phishing"})
    client.post("/domain/1/label", data={"label": "bukan", "reason": "ternyata sah"})
    import src.api.app as app_module

    with app_module._sf() as s:
        rows = s.query(ManualLabel).filter(ManualLabel.domain_id == 1).all()
    assert len(rows) == 1 and rows[0].label == "bukan"


def test_penyaring_label_belum(client):
    assert "bri-palsu.top" in client.get("/?label=belum").text
    client.post("/domain/1/label", data={"label": "phishing"})
    assert "bri-palsu.top" not in client.get("/?label=belum").text


def test_halaman_metrik_dirender(client):
    r = client.get("/metrik")
    assert r.status_code == 200
    assert "akurasi" in r.text.lower()  # catatan metodologis wajib tampil


def test_screenshot_tidak_ada_404(client):
    assert client.get("/screenshot/1").status_code == 404
