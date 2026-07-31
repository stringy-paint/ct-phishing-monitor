"""Ekspor CSV untuk keluaran terukur (spesifikasi bagian 10).

    python -m src.export                    # semua ke data/exports/
    python -m src.export --only metrik

Tujuh berkas:

1. ``metrik-ambang.csv``      presisi/recall/F1 tiap penilai pada tiap ambang
2. ``waktu-proses.csv``       waktu proses median & persentil per penilai
3. ``penilai-c-per-model.csv``waktu proses & token Penilai C, per model
4. ``keunggulan-waktu.csv``   sebaran keunggulan waktu per sumber daftar hitam
5. ``b-tangkap-a-lolos.csv``  kandidat yang tertangkap B tetapi lolos A
6. ``kesepakatan.csv``        matriks kesepakatan antar-penilai
7. ``perbandingan-model.csv`` perbandingan antar-model (bila lebih dari satu)

**Catatan metodologis yang dipakai konsisten di seluruh berkas:** ketimpangan
kelas di sini ekstrem, sehingga **akurasi tidak pernah dilaporkan** — hanya
presisi, recall, F1, dan data mentah untuk kurva presisi-recall. Untuk waktu
proses dilaporkan **median dan persentil**, bukan rata-rata, karena server
bersama menghasilkan pencilan.

Kebenaran acuan: label manual bila ada, jika tidak maka kemunculan di daftar
hitam. Kandidat tanpa keduanya dihitung sebagai negatif — asumsi ini
dinyatakan eksplisit di kolom ``basis_label`` agar dapat dibahas di Bab IV.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path

from sqlalchemy import func, select

from src.config import get_settings
from src.db import (
    BlacklistHit,
    Domain,
    ManualLabel,
    Score,
    create_session_factory,
)

AMBANG = list(range(0, 101, 5))
SCORERS = ("rule", "embedding", "llm")


def _tulis(path: Path, header: list[str], baris: list[list]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(baris)
    return path


def muat_kebenaran(session) -> tuple[dict[int, bool], dict[int, str]]:
    """(domain_id -> positif?, domain_id -> basis label)."""
    label: dict[int, bool] = {}
    basis: dict[int, str] = {}

    # "tidak dapat dipastikan" berarti peneliti sudah melihatnya dan TIDAK
    # dapat memutuskan. Menjatuhkannya ke "diasumsikan negatif" akan
    # menghukum penilai yang menandainya — persis kasus yang paling sulit.
    # Karena itu domain tersebut dikeluarkan sepenuhnya dari metrik.
    dikecualikan: set[int] = set()
    for domain_id, nilai in session.execute(
        select(ManualLabel.domain_id, ManualLabel.label)
    ).all():
        if nilai == "tidak_pasti":
            dikecualikan.add(domain_id)
            basis[domain_id] = "dikecualikan_tidak_pasti"
            continue
        label[domain_id] = nilai == "phishing"
        basis[domain_id] = "label_manual"

    for (domain_id,) in session.execute(
        select(BlacklistHit.domain_id).distinct()
    ).all():
        if domain_id in dikecualikan:
            continue
        # Label manual eksplisit menang atas daftar hitam: peneliti melihat
        # halamannya, daftar hitam bisa keliru atau basi.
        if domain_id not in label:
            label[domain_id] = True
            basis[domain_id] = "daftar_hitam"

    for (domain_id,) in session.execute(
        select(Domain.id).where(Domain.is_candidate.is_(True))
    ).all():
        if domain_id in dikecualikan or domain_id in label:
            continue
        label[domain_id] = False
        basis[domain_id] = "diasumsikan_negatif"
    return label, basis


def muat_skor(session) -> dict[str, dict[str, dict[int, int]]]:
    """scorer -> model_id -> domain_id -> skor (hanya yang benar-benar dinilai).

    Dibatasi pada kandidat AKTIF: skor lama milik domain yang kemudian
    dicoret penyaring tetap tersimpan di basis data (sengaja, agar dapat
    ditinjau), tetapi tidak boleh ikut ke metrik dan matriks kesepakatan.
    """
    aktif = {
        i
        for (i,) in session.execute(
            select(Domain.id).where(Domain.is_candidate.is_(True))
        ).all()
    }
    out: dict[str, dict[str, dict[int, int]]] = defaultdict(lambda: defaultdict(dict))
    for s in session.scalars(select(Score).where(Score.score >= 0)).all():
        if s.domain_id not in aktif:
            continue
        kunci_model = s.model_id or "(bawaan)"
        sebelumnya = out[s.scorer][kunci_model].get(s.domain_id)
        if sebelumnya is None or s.score > sebelumnya:
            out[s.scorer][kunci_model][s.domain_id] = s.score
    return out


def metrik_pada_ambang(skor: dict[int, int], label: dict[int, bool], ambang: int) -> dict:
    tp = fp = fn = tn = 0
    for domain_id, nilai in skor.items():
        if domain_id not in label:
            continue
        diprediksi = nilai >= ambang
        aktual = label[domain_id]
        if diprediksi and aktual:
            tp += 1
        elif diprediksi and not aktual:
            fp += 1
        elif not diprediksi and aktual:
            fn += 1
        else:
            tn += 1
    presisi = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * presisi * recall / (presisi + recall) if (presisi + recall) else 0.0
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "presisi": round(presisi, 4), "recall": round(recall, 4), "f1": round(f1, 4),
    }


def ekspor_metrik(session, out_dir: Path) -> Path:
    label, _ = muat_kebenaran(session)
    semua = muat_skor(session)
    baris = []
    for scorer in SCORERS:
        for model_id, skor in semua.get(scorer, {}).items():
            for ambang in AMBANG:
                m = metrik_pada_ambang(skor, label, ambang)
                baris.append(
                    [scorer, model_id, ambang, len(skor),
                     m["tp"], m["fp"], m["fn"], m["tn"],
                     m["presisi"], m["recall"], m["f1"]]
                )
    return _tulis(
        out_dir / "metrik-ambang.csv",
        ["penilai", "model_id", "ambang", "n_dinilai", "tp", "fp", "fn", "tn",
         "presisi", "recall", "f1"],
        baris,
    )


def ekspor_waktu(session, out_dir: Path) -> Path:
    baris = []
    for scorer in SCORERS:
        rows = session.execute(
            select(Score.model_id, Score.duration_ms, Score.details_json)
            .join(Domain, Domain.id == Score.domain_id)
            .where(
                # Baris belum_dinilai dikecualikan: latensi panggilan yang gagal
                # (mis. habis waktu) bukan ukuran waktu proses penilaian.
                Score.scorer == scorer,
                Score.score >= 0,
                Score.duration_ms.isnot(None),
                Domain.is_candidate.is_(True),
            )
        ).all()
        per_model: dict[str, list[float]] = defaultdict(list)
        for model_id, ms, details in rows:
            nilai = float(ms)
            # Penilai A berjalan di bawah 1 ms; presisi mikrodetiknya disimpan
            # di details agar median tidak membulat menjadi nol.
            if details:
                try:
                    us = json.loads(details).get("duration_us")
                    if us:
                        nilai = us / 1000.0
                except json.JSONDecodeError:
                    pass
            per_model[model_id or "(bawaan)"].append(nilai)
        for model_id, nilai in per_model.items():
            nilai.sort()
            n = len(nilai)
            baris.append(
                [scorer, model_id, n,
                 round(statistics.median(nilai), 4),
                 round(nilai[int(n * 0.25)], 4),
                 round(nilai[int(n * 0.75)], 4),
                 round(nilai[int(n * 0.95)], 4),
                 round(min(nilai), 4), round(max(nilai), 4)]
            )
    return _tulis(
        out_dir / "waktu-proses.csv",
        ["penilai", "model_id", "n", "median_ms", "p25_ms", "p75_ms", "p95_ms",
         "min_ms", "maks_ms"],
        baris,
    )


def ekspor_penilai_c(session, out_dir: Path) -> Path:
    rows = session.execute(
        select(
            Score.provider, Score.model_id, Score.prompt_version,
            func.count(Score.id), func.sum(Score.prompt_tokens),
            func.sum(Score.completion_tokens),
        )
        .where(Score.scorer == "llm", Score.score >= 0)
        .group_by(Score.provider, Score.model_id, Score.prompt_version)
    ).all()
    baris = []
    for provider, model_id, prompt_version, n, pt, ct in rows:
        durasi = [
            d for (d,) in session.execute(
                select(Score.duration_ms).where(
                    Score.scorer == "llm",
                    Score.provider == provider,
                    Score.model_id == model_id,
                    Score.prompt_version == prompt_version,
                    Score.score >= 0,
                    Score.duration_ms.isnot(None),
                )
            ).all()
        ]
        belum = session.scalar(
            select(func.count(Score.id)).where(
                Score.scorer == "llm",
                Score.model_id == model_id,
                Score.prompt_version == prompt_version,
                Score.score < 0,
            )
        ) or 0
        durasi.sort()
        baris.append(
            [provider, model_id, prompt_version, n, belum,
             round(statistics.median(durasi), 1) if durasi else "",
             durasi[int(len(durasi) * 0.95)] if durasi else "",
             pt or 0, ct or 0,
             round((pt or 0) / n, 1) if n else "",
             round((ct or 0) / n, 1) if n else ""]
        )
    return _tulis(
        out_dir / "penilai-c-per-model.csv",
        ["provider", "model_id", "prompt_version", "n_dinilai", "n_belum_dinilai",
         "latensi_median_ms", "latensi_p95_ms", "total_prompt_tokens",
         "total_completion_tokens", "rata_prompt_tokens", "rata_completion_tokens"],
        baris,
    )


def ekspor_keunggulan(session, out_dir: Path) -> Path:
    rows = session.execute(
        select(
            Domain.domain, BlacklistHit.source, BlacklistHit.lead_time_hours,
            BlacklistHit.first_listed_at, BlacklistHit.detected_at,
            Domain.first_seen_at,
        ).join(Domain, Domain.id == BlacklistHit.domain_id)
    ).all()
    baris = [
        [domain, source,
         round(lead, 2) if lead is not None else "",
         first_listed.isoformat() if first_listed else "",
         detected.isoformat() if detected else "",
         seen.isoformat() if seen else "",
         "eksak" if first_listed else "batas_atas"]
        for domain, source, lead, first_listed, detected, seen in rows
    ]
    return _tulis(
        out_dir / "keunggulan-waktu.csv",
        ["domain", "sumber", "keunggulan_jam", "first_listed_at", "detected_at",
         "terlihat_di_ct", "ketepatan"],
        baris,
    )


def ekspor_b_tangkap_a_lolos(session, out_dir: Path, ambang: int = 41) -> Path:
    semua = muat_skor(session)
    rule = {}
    for skor in semua.get("rule", {}).values():
        rule.update(skor)
    baris = []
    nama = {
        d_id: dom
        for d_id, dom in session.execute(select(Domain.id, Domain.domain)).all()
    }
    for model_id, skor_b in semua.get("embedding", {}).items():
        for domain_id, nilai_b in skor_b.items():
            nilai_a = rule.get(domain_id)
            if nilai_b >= ambang and (nilai_a is None or nilai_a < ambang):
                baris.append(
                    [nama.get(domain_id, "?"), model_id, nilai_b,
                     nilai_a if nilai_a is not None else "", ambang]
                )
    baris.sort(key=lambda r: -r[2])
    return _tulis(
        out_dir / "b-tangkap-a-lolos.csv",
        ["domain", "model_embedding", "skor_b", "skor_a", "ambang"],
        baris,
    )


def ekspor_kesepakatan(session, out_dir: Path, ambang: int = 41) -> Path:
    semua = muat_skor(session)
    gabung: dict[str, dict[int, int]] = {}
    for scorer in SCORERS:
        gabung[scorer] = {}
        for skor in semua.get(scorer, {}).values():
            for domain_id, nilai in skor.items():
                sebelumnya = gabung[scorer].get(domain_id)
                if sebelumnya is None or nilai > sebelumnya:
                    gabung[scorer][domain_id] = nilai

    baris = []
    for i, a in enumerate(SCORERS):
        for b in SCORERS[i + 1 :]:
            bersama = set(gabung[a]) & set(gabung[b])
            if not bersama:
                baris.append([a, b, ambang, 0, 0, 0, 0, 0, "", ""])
                continue
            aa = ab = ba = bb = 0
            for domain_id in bersama:
                pa = gabung[a][domain_id] >= ambang
                pb = gabung[b][domain_id] >= ambang
                if pa and pb:
                    aa += 1
                elif pa and not pb:
                    ab += 1
                elif not pa and pb:
                    ba += 1
                else:
                    bb += 1
            n = len(bersama)
            sepakat = (aa + bb) / n
            # Kappa Cohen: memperhitungkan kesepakatan kebetulan, penting
            # justru karena kelas positifnya sangat jarang.
            pa_pos = (aa + ab) / n
            pb_pos = (aa + ba) / n
            kebetulan = pa_pos * pb_pos + (1 - pa_pos) * (1 - pb_pos)
            kappa = (sepakat - kebetulan) / (1 - kebetulan) if kebetulan < 1 else float("nan")
            baris.append(
                [a, b, ambang, n, aa, ab, ba, bb, round(sepakat, 4), round(kappa, 4)]
            )
    return _tulis(
        out_dir / "kesepakatan.csv",
        ["penilai_a", "penilai_b", "ambang", "n_bersama",
         "keduanya_positif", "hanya_a", "hanya_b", "keduanya_negatif",
         "proporsi_sepakat", "kappa_cohen"],
        baris,
    )


def ekspor_perbandingan_model(session, out_dir: Path) -> Path:
    semua = muat_skor(session)
    label, _ = muat_kebenaran(session)
    baris = []
    for scorer in SCORERS:
        model_ids = list(semua.get(scorer, {}))
        if len(model_ids) < 2:
            continue
        for model_id in model_ids:
            skor = semua[scorer][model_id]
            terbaik = max(
                (metrik_pada_ambang(skor, label, t) | {"ambang": t} for t in AMBANG),
                key=lambda m: m["f1"],
            )
            nilai = sorted(skor.values())
            baris.append(
                [scorer, model_id, len(skor),
                 terbaik["ambang"], terbaik["presisi"], terbaik["recall"], terbaik["f1"],
                 round(statistics.median(nilai), 1), max(nilai)]
            )
    return _tulis(
        out_dir / "perbandingan-model.csv",
        ["penilai", "model_id", "n_dinilai", "ambang_f1_terbaik",
         "presisi", "recall", "f1", "skor_median", "skor_maks"],
        baris,
    )


EKSPORTIR = {
    "metrik": ekspor_metrik,
    "waktu": ekspor_waktu,
    "penilai-c": ekspor_penilai_c,
    "keunggulan": ekspor_keunggulan,
    "b-tangkap-a-lolos": ekspor_b_tangkap_a_lolos,
    "kesepakatan": ekspor_kesepakatan,
    "perbandingan-model": ekspor_perbandingan_model,
}


def main() -> None:
    p = argparse.ArgumentParser(description="Ekspor CSV keluaran bagian 10")
    p.add_argument("--only", choices=list(EKSPORTIR), help="hanya satu berkas")
    p.add_argument("--out-dir")
    args = p.parse_args()

    settings = get_settings()
    out_dir = Path(args.out_dir or settings.export_dir)
    sf = create_session_factory(settings.db_url)

    pilihan = [args.only] if args.only else list(EKSPORTIR)
    with sf() as s:
        for nama in pilihan:
            path = EKSPORTIR[nama](s, out_dir)
            n = sum(1 for _ in path.open(encoding="utf-8")) - 1
            print(f"  {nama:22s} -> {path}  ({n} baris)")

    print(
        "\nCatatan: akurasi sengaja TIDAK diekspor (ketimpangan kelas ekstrem). "
        "Gunakan presisi, recall, F1, dan kurva presisi-recall dari metrik-ambang.csv."
    )


if __name__ == "__main__":
    main()
