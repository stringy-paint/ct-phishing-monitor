"""Kalibrasi periode pertama dan evaluasi pada periode uji yang terpisah."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
from pathlib import Path

import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, cohen_kappa_score, precision_recall_curve
from sklearn.pipeline import make_pipeline

from src.cascade import Cascade
from src.cohort import LABELS, METHODS, write_csv, write_json
from src.db import utcnow

GRID = tuple(range(0, 106, 5))
COHORT_KEYS = ("boundaries", "identities", "seed", "size", "pilot", "targets_sha256")


def _csv_by_id(path: Path, column: str, expected: set[int], *, partial: bool = False):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not {"id", column}.issubset(reader.fieldnames or []):
            raise ValueError(f"{path.name}: kolom id dan {column} wajib ada")
        for row in reader:
            key = int(row["id"])
            if key in rows or key not in expected:
                raise ValueError(f"{path.name}: ID berulang atau di luar kohor: {key}")
            rows[key] = row[column].strip()
    if not partial and rows.keys() != expected:
        raise ValueError(f"{path.name}: belum semua ID diisi")
    return rows


def _load_labels(folder: Path):
    cohort = json.loads((folder / "cohort.json").read_text(encoding="utf-8"))
    rows = cohort["rows"]
    ids = {row["id"] for row in rows}
    if len(ids) != len(rows):
        raise ValueError("ID dalam kohor berulang")
    first = _csv_by_id(folder / "pelabel-1.csv", "label", ids)
    second = _csv_by_id(folder / "pelabel-2.csv", "label", ids)
    for labels in (first, second):
        if not set(labels.values()) <= set(LABELS):
            raise ValueError(f"{folder.name}: isi semua label dengan {', '.join(LABELS)}")
    disagreements = {i for i in ids if first[i] != second[i]}
    decisions_file = folder / "adjudikasi.csv"
    if disagreements and not decisions_file.exists():
        write_csv(
            decisions_file, ("id", "fqdn", "label_1", "label_2", "label", "reason"),
            (dict(id=r["id"], fqdn=r["fqdn"], label_1=first[r["id"]],
                  label_2=second[r["id"]], label="", reason="")
             for r in rows if r["id"] in disagreements),
        )
        raise ValueError(f"Ada {len(disagreements)} selisih label; isi {decisions_file}")
    decisions = (
        _csv_by_id(decisions_file, "label", disagreements) if disagreements else {}
    )
    if not set(decisions.values()) <= set(LABELS):
        raise ValueError(f"{decisions_file.name}: isi seluruh label hasil adjudikasi")
    for row in rows:
        key = row["id"]
        row["ratings"] = [first[key], second[key]]
        row["label"] = decisions.get(key, first[key])
    return cohort


def _agreement(rows):
    first, second = zip(*(r["ratings"] for r in rows))
    agreement = sum(a == b for a, b in zip(first, second))
    kappa = float(cohen_kappa_score(first, second, labels=LABELS)) if len(set(first + second)) > 1 else None
    return dict(n=len(rows), agreement=agreement / len(rows), kappa=kappa,
                disagreements=len(rows) - agreement,
                uncertain=sum(r["label"] == "tidak_pasti" for r in rows))


def _definitive(rows, phase: str):
    resolved = [r for r in rows if r["phase"] == phase and r["label"] != "tidak_pasti"]
    y = np.array([r["label"] == "phishing" for r in resolved], dtype=bool)
    if len(set(y)) != 2:
        raise ValueError(f"Fase {phase} perlu contoh phishing dan bukan phishing yang terverifikasi")
    weights = np.array([r["stratum_population"] / r["stratum_sample"] for r in resolved])
    return resolved, y, weights


def _metrics(y, predicted, weights):
    tp = float(weights[y & predicted].sum())
    fp = float(weights[~y & predicted].sum())
    fn = float(weights[y & ~predicted].sum())
    tn = float(weights[~y & ~predicted].sum())
    return dict(
        tp=tp, fp=fp, fn=fn, tn=tn,
        precision=tp / (tp + fp) if tp + fp else 0.0,
        recall=tp / (tp + fn) if tp + fn else 0.0,
        f1=2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0,
    )


def _threshold(values, y, weights):
    return max(GRID, key=lambda t: (_metrics(y, values >= t, weights)["f1"], t))


def _fit(rows):
    train, y, weights = _definitive(rows, "train")
    model = make_pipeline(
        TfidfVectorizer(analyzer="char", ngram_range=(2, 4), sublinear_tf=True),
        LogisticRegression(max_iter=1000, random_state=42),
    )
    model.fit([r["fqdn"] for r in train], y, logisticregression__sample_weight=weights)
    return model


def _scores(rows, model, timing=False):
    values = {m: np.array([r["scores"][m] for r in rows]) for m in METHODS}
    if timing:
        from time import perf_counter
        started = perf_counter()
    values["ml"] = 100 * model.predict_proba([r["fqdn"] for r in rows])[:, 1]
    return values, (1000 * (perf_counter() - started) / len(rows) if timing else None)


def _calibrate_cascade(rule, llm, y, weights, min_precision, min_hits):
    best = None
    winner = None
    for low in GRID:
        for high in GRID:
            if high < low:
                continue
            grey = (rule >= low) & (rule < high)
            direct = rule >= high
            for alert in GRID:
                f1 = _metrics(y, direct | (grey & (llm >= alert)), weights)["f1"]
                if best is not None and f1 < best[0]:
                    continue
                for block in reversed(GRID):
                    if block < alert:
                        break
                    blocked = direct | (grey & (llm >= block))
                    if blocked.any() and (
                        (blocked & y).sum() < min_hits
                        or _metrics(y, blocked, weights)["precision"] < min_precision
                    ):
                        continue
                    objective = (f1, -float(weights[grey].sum()), float(weights[blocked & y].sum()), high, block)
                    if best is None or objective > best:
                        best, winner = objective, Cascade(low, high, alert, block)
    return winner


def _digest(rows):
    content = json.dumps(rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def calibrate(cohort, min_precision: float, min_hits: int):
    rows = [row for row in cohort["rows"] if row["phase"] != "test"]
    model = _fit(rows)
    ref, y, weights = _definitive(rows, "calibration")
    scores, _ = _scores(ref, model)
    policy = _calibrate_cascade(scores["rule"], scores["llm"], y, weights, min_precision, min_hits)
    return dict(
        **{key: cohort[key] for key in COHORT_KEYS},
        thresholds={m: _threshold(v, y, weights) for m, v in scores.items()},
        cascade=vars(policy), min_block_precision=min_precision, min_block_positives=min_hits,
        label_agreement=_agreement(rows), period1_sha256=_digest(rows),
        sklearn_version=sklearn.__version__, calibrated_at=utcnow().isoformat(),
    )


def _record_method(name, values, decision, y, weights, *, threshold=None):
    return dict(
        method=name, n=len(y), threshold=threshold,
        sample=_metrics(y, decision, np.ones(len(y))),
        weighted=_metrics(y, decision, weights),
        average_precision=float(average_precision_score(y, values, sample_weight=weights)),
    )


def evaluate(training, testing, frozen, out: Path, compare: Path | None, compare_threshold: float,
             include_fqdn: bool):
    if any(training[k] != frozen[k] or testing[k] != frozen[k] for k in COHORT_KEYS):
        raise ValueError("Batas waktu, identitas model, seed dan ukuran kohor harus sama.")
    if frozen["sklearn_version"] != sklearn.__version__:
        raise ValueError("Versi scikit-learn harus sama dengan proses kalibrasi.")
    period1 = [r for r in training["rows"] if r["phase"] != "test"]
    period2 = [r for r in testing["rows"] if r["phase"] == "test"]
    if frozen["period1_sha256"] != _digest(period1):
        raise ValueError("Data atau label periode 1 telah berubah setelah kalibrasi.")
    if {r["group"] for r in period1} & {r["group"] for r in period2}:
        raise ValueError("Ditemukan kelompok domain yang sama pada kedua periode.")
    ref, y, weights = _definitive(period2, "test")
    model = _fit(period1)
    scores, runtime = _scores(ref, model, timing=True)
    decisions = {m: v >= frozen["thresholds"][m] for m, v in scores.items()}
    results = [
        _record_method(m, scores[m], decisions[m], y, weights, threshold=frozen["thresholds"][m])
        for m in scores
    ]
    curve = []
    for item in results:
        method = item["method"]
        if method == "ml":
            item["batch_average_ms"] = runtime
        else:
            values = [r["duration_ms"][method] for r in ref if r["duration_ms"][method] is not None]
            item["latency_n"] = len(values)
            item["median_ms"] = statistics.median(values) if values else None
            item["p95_ms"] = float(np.percentile(values, 95)) if values else None
        precision, recall, thresholds = precision_recall_curve(y, scores[method], sample_weight=weights)
        curve.extend(dict(method=method, threshold=float(t), precision=float(p), recall=float(r))
                     for t, p, r in zip(thresholds, precision, recall))
        curve.append(dict(method=method, threshold="", precision=1.0, recall=0.0))
    policy = Cascade(**frozen["cascade"])
    # Beban model dihitung dari seluruh sampel periode uji, termasuk status
    # belum pasti. Metrik klasifikasi memakai label definitif bersama.
    llm_used = np.array([policy.uses_llm(r["scores"]["rule"]) for r in period2])
    workload_weights = np.array([r["stratum_population"] / r["stratum_sample"] for r in period2])
    measured = [(r["duration_ms"]["llm"], use) for r, use in zip(period2, llm_used)
                if r["duration_ms"]["llm"] is not None]
    total_llm_ms = sum(duration for duration, _ in measured)
    estimated_cascade_llm_ms = sum(duration for duration, used in measured if used)
    actions = np.array([policy.action(r["scores"]["rule"], r["scores"]["llm"]) for r in ref])
    casc = _metrics(y, actions != "ignore", weights)
    baseline = next(r for r in results if r["method"] == "llm")
    report = dict(
        boundaries=frozen["boundaries"], pilot=frozen["pilot"], coverage=testing["coverage"]["test"],
        label_agreement=_agreement(period2), methods=results,
        cascade=dict(
            policy=frozen["cascade"], sample=_metrics(y, actions != "ignore", np.ones(len(y))),
            weighted=casc, block_metrics=_metrics(y, actions == "block", weights),
            n_workload=len(period2), n_sent_to_llm=int(llm_used.sum()),
            llm_reduction_pct=100 * (1 - float(llm_used.mean())),
            weighted_llm_reduction_pct=100 * (1 - float(np.average(llm_used, weights=workload_weights))),
            replay_llm_inference_n=len(measured), replay_llm_inference_ms=total_llm_ms,
            replay_cascade_llm_inference_ms=estimated_cascade_llm_ms,
            f1_delta_vs_llm_pp=100 * (casc["f1"] - baseline["weighted"]["f1"]),
        ),
    )
    if compare is not None:
        comparison = _csv_by_id(compare, "score", {r["id"] for r in period2}, partial=True)
        paired = np.array([r["id"] in comparison for r in ref])
        values = np.array([float(comparison[r["id"]]) for r in ref if r["id"] in comparison])
        if not np.all((values >= 0) & (values <= 100)) or len(set(y[paired])) != 2:
            raise ValueError("DomainLynx perlu skor 0–100 dan dua kelas pada subset berpasangan.")
        paired_results = [_record_method(
            "domainlynx", values, values >= compare_threshold,
            y[paired], weights[paired], threshold=compare_threshold,
        )]
        paired_results.extend(
            _record_method(m, v[paired], decisions[m][paired], y[paired], weights[paired],
                           threshold=frozen["thresholds"][m])
            for m, v in scores.items()
        )
        report["domainlynx_paired"] = dict(
            predicted=len(values), eligible=len(y), threshold=compare_threshold,
            predictions_sha256=hashlib.sha256(compare.read_bytes()).hexdigest(), methods=paired_results,
        )
    fields = ["id", "phase", "category", "score_band", "stratum_population", "stratum_sample",
              "rule", "embedding", "llm", "rating_1", "rating_2", "label"]
    if include_fqdn:
        fields.append("fqdn_defanged")
    release = []
    for index, row in enumerate(period1 + period2, start=1):
        public = {key: row[key] for key in fields if key in row and key != "id"}
        public.update(id=f"s{index:05d}", **row["scores"],
                      rating_1=row["ratings"][0], rating_2=row["ratings"][1])
        if include_fqdn:
            public["fqdn_defanged"] = row["fqdn"].replace(".", "[.]")
        release.append(public)
    write_csv(out / "dataset-staging.csv", fields, release)
    write_json(out / "dataset-metadata.json", dict(
        **{key: frozen[key] for key in COHORT_KEYS},
        columns=fields, n=len(release), coverage=training["coverage"] | testing["coverage"],
        label_values=LABELS, fields_contain_defanged_fqdn=include_fqdn,
        sampling_weight="stratum_population / stratum_sample",
    ))
    write_csv(out / "precision-recall.csv", ("method", "threshold", "precision", "recall"), curve)
    write_json(out / "hasil-uji.json", report)
    return report


def main() -> None:
    p = argparse.ArgumentParser(description="Kalibrasi temporal dan evaluasi eksperimen skripsi.")
    subs = p.add_subparsers(dest="command", required=True)
    cal = subs.add_parser("calibrate")
    cal.add_argument("--cohort", type=Path, required=True)
    cal.add_argument("--out", type=Path, required=True)
    cal.add_argument("--min-block-precision", type=float, default=0.99)
    cal.add_argument("--min-block-positives", type=int, default=10)
    test = subs.add_parser("evaluate")
    test.add_argument("--period1", type=Path, required=True)
    test.add_argument("--period2", type=Path, required=True)
    test.add_argument("--calibration", type=Path, required=True)
    test.add_argument("--out", type=Path, required=True)
    test.add_argument("--domainlynx", type=Path)
    test.add_argument("--domainlynx-threshold", type=float, default=50)
    test.add_argument("--public-with-fqdn", action="store_true")
    args = p.parse_args()
    try:
        if args.out.exists():
            raise ValueError("Gunakan keluaran baru agar hasil sebelumnya tetap utuh.")
        if args.command == "calibrate":
            if not 0 < args.min_block_precision <= 1 or args.min_block_positives < 1:
                raise ValueError("Presisi blok wajib di (0,1] dan minimum positif harus ≥ 1.")
            cohort = _load_labels(args.cohort)
            write_json(args.out, calibrate(cohort, args.min_block_precision, args.min_block_positives))
        else:
            if not 0 <= args.domainlynx_threshold <= 100:
                raise ValueError("Ambang DomainLynx wajib di rentang 0–100.")
            first = _load_labels(args.period1)
            second = first if args.period2 == args.period1 else _load_labels(args.period2)
            frozen = json.loads(args.calibration.read_text(encoding="utf-8"))
            evaluate(first, second, frozen, args.out, args.domainlynx, args.domainlynx_threshold,
                     args.public_with_fqdn)
    except (OSError, ValueError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
