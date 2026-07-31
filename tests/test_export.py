"""Uji ekspor CSV keluaran bagian 10 (metrik, kesepakatan, keunggulan waktu)."""

from datetime import timedelta

import pytest

from src.db import (
    BlacklistHit,
    Certificate,
    Domain,
    ManualLabel,
    Score,
    create_session_factory,
    utcnow,
)
from src.export import (
    ekspor_b_tangkap_a_lolos,
    ekspor_kesepakatan,
    ekspor_keunggulan,
    ekspor_metrik,
    ekspor_waktu,
    metrik_pada_ambang,
    muat_kebenaran,
)


@pytest.fixture
def session(tmp_path):
    sf = create_session_factory(f"sqlite:///{tmp_path/'e.sqlite3'}")
    with sf() as s:
        cert = Certificate(
            log_id="L", entry_index=0, seen_at=utcnow(), issuer="Let's Encrypt",
            serial_hash="h",
        )
        s.add(cert)
        s.flush()
        for i, nama in enumerate(["jahat1.top", "jahat2.top", "netral1.com", "netral2.com"]):
            s.add(
                Domain(
                    id=i + 1, domain=nama, first_seen_at=utcnow(),
                    certificate_id=cert.id, is_candidate=True,
                )
            )
        s.flush()
        # jahat1: label manual phishing; jahat2: masuk daftar hitam
        s.add(ManualLabel(domain_id=1, label="phishing", labeled_at=utcnow()))
        s.add(
            BlacklistHit(
                domain_id=2, source="openphish", detected_at=utcnow(),
                first_listed_at=utcnow() - timedelta(hours=5), lead_time_hours=-5.0,
            )
        )
        s.add(ManualLabel(domain_id=3, label="bukan", labeled_at=utcnow()))
        s.commit()
        yield s


def _skor(s, domain_id, scorer, nilai, model_id="", **kw):
    s.add(
        Score(
            domain_id=domain_id, scorer=scorer, score=nilai, computed_at=utcnow(),
            duration_ms=kw.pop("duration_ms", 10), provider=kw.pop("provider", ""),
            model_id=model_id, prompt_version=kw.pop("prompt_version", ""), **kw,
        )
    )


def test_kebenaran_acuan_dari_label_dan_daftar_hitam(session):
    label, basis = muat_kebenaran(session)
    assert label[1] is True and basis[1] == "label_manual"
    assert label[2] is True and basis[2] == "daftar_hitam"
    assert label[3] is False and basis[3] == "label_manual"
    assert label[4] is False and basis[4] == "diasumsikan_negatif"


def test_label_tidak_pasti_dikeluarkan_dari_metrik(session):
    session.add(ManualLabel(domain_id=4, label="tidak_pasti", labeled_at=utcnow()))
    session.commit()
    label, basis = muat_kebenaran(session)
    # Dikeluarkan sepenuhnya — bukan dijatuhkan menjadi negatif, karena itu
    # akan menghukum penilai pada kasus yang peneliti sendiri tak bisa putuskan.
    assert 4 not in label
    assert basis[4] == "dikecualikan_tidak_pasti"


def test_tidak_pasti_menang_atas_daftar_hitam(session):
    session.add(ManualLabel(domain_id=2, label="tidak_pasti", labeled_at=utcnow()))
    session.commit()
    label, _ = muat_kebenaran(session)
    assert 2 not in label


def test_label_manual_bukan_menang_atas_daftar_hitam(session):
    from src.db import BlacklistHit

    session.add(
        BlacklistHit(domain_id=3, source="urlhaus", detected_at=utcnow())
    )
    session.commit()
    label, basis = muat_kebenaran(session)
    # domain 3 berlabel manual 'bukan'; daftar hitam tidak boleh menimpanya.
    assert label[3] is False and basis[3] == "label_manual"


def test_metrik_pada_ambang_menghitung_benar():
    skor = {1: 90, 2: 80, 3: 10, 4: 5}
    label = {1: True, 2: True, 3: False, 4: False}
    m = metrik_pada_ambang(skor, label, 50)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (2, 0, 0, 2)
    assert m["presisi"] == 1.0 and m["recall"] == 1.0 and m["f1"] == 1.0


def test_metrik_ambang_terlalu_rendah_menurunkan_presisi():
    skor = {1: 90, 3: 10}
    label = {1: True, 3: False}
    m = metrik_pada_ambang(skor, label, 5)
    assert m["presisi"] == 0.5 and m["recall"] == 1.0


def test_ekspor_metrik_menulis_semua_ambang(session, tmp_path):
    for i, nilai in [(1, 90), (2, 80), (3, 10), (4, 5)]:
        _skor(session, i, "rule", nilai)
    session.commit()
    path = ekspor_metrik(session, tmp_path)
    isi = path.read_text(encoding="utf-8").splitlines()
    assert isi[0].startswith("penilai,model_id,ambang")
    assert len(isi) == 1 + 21  # 21 ambang (0..100 langkah 5)
    assert "akurasi" not in isi[0], "akurasi tidak boleh diekspor"


def test_ekspor_waktu_memakai_presisi_mikrodetik(session, tmp_path):
    import json

    session.add(
        Score(
            domain_id=1, scorer="rule", score=50, computed_at=utcnow(),
            duration_ms=1, provider="", model_id="", prompt_version="",
            details_json=json.dumps({"duration_us": 30}),
        )
    )
    session.commit()
    path = ekspor_waktu(session, tmp_path)
    baris = path.read_text(encoding="utf-8").splitlines()[1]
    # 30 us = 0.03 ms, bukan 1 ms
    assert "0.03" in baris


def test_ekspor_keunggulan_menandai_ketepatan(session, tmp_path):
    path = ekspor_keunggulan(session, tmp_path)
    isi = path.read_text(encoding="utf-8")
    assert "eksak" in isi  # first_listed_at terisi


def test_ekspor_keunggulan_batas_atas_bila_waktu_tidak_diketahui(session, tmp_path):
    session.add(
        BlacklistHit(
            domain_id=1, source="urlhaus", detected_at=utcnow(),
            first_listed_at=None, lead_time_hours=12.0,
        )
    )
    session.commit()
    isi = ekspor_keunggulan(session, tmp_path).read_text(encoding="utf-8")
    assert "batas_atas" in isi


def test_b_tangkap_a_lolos(session, tmp_path):
    _skor(session, 1, "rule", 10)
    _skor(session, 1, "embedding", 80, model_id="m1")
    _skor(session, 2, "rule", 90)
    _skor(session, 2, "embedding", 85, model_id="m1")
    session.commit()
    isi = ekspor_kesepakatan and ekspor_b_tangkap_a_lolos(session, tmp_path).read_text(
        encoding="utf-8"
    )
    assert "jahat1.top" in isi  # B tinggi, A rendah
    assert "jahat2.top" not in isi  # keduanya tinggi


def test_kesepakatan_menghitung_kappa(session, tmp_path):
    for i, (a, b) in enumerate([(90, 90), (80, 10), (10, 80), (5, 5)], start=1):
        _skor(session, i, "rule", a)
        _skor(session, i, "embedding", b, model_id="m1")
    session.commit()
    baris = ekspor_kesepakatan(session, tmp_path).read_text(encoding="utf-8").splitlines()
    header, isi = baris[0], baris[1:]
    assert "kappa_cohen" in header
    rule_emb = [r for r in isi if r.startswith("rule,embedding")][0].split(",")
    # n_bersama=4, keduanya_positif=1, hanya_a=1, hanya_b=1, keduanya_negatif=1
    assert rule_emb[3:8] == ["4", "1", "1", "1", "1"]
