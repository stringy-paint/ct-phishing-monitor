"""Kohor temporal, ekspor tugas pelabelan, dan identitas penilai penelitian."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import tldextract
from sqlalchemy import select

from src.config import get_settings
from src.db import Domain, Score, Verification, as_utc, create_session_factory
from src.filter.candidates import load_targets

METHODS = ("rule", "embedding", "llm")
PHASES = ("train", "calibration", "test")
LABELS = ("phishing", "bukan", "tidak_pasti")
_EXTRACT = tldextract.TLDExtract(suffix_list_urls=(), include_psl_private_domains=True)


def utc_timestamp(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0):
        raise ValueError("waktu harus menggunakan UTC (akhiran Z atau +00:00)")
    return stamp


def score_query(method: str, identity: list[str]):
    provider, model, prompt = identity
    return select(Score).where(
        Score.scorer == method, Score.provider == provider,
        Score.model_id == model, Score.prompt_version == prompt,
        Score.score.between(0, 100),
    )


def scores_for(session, identities):
    scores = defaultdict(dict)
    for method, identity in identities.items():
        q = score_query(method, identity).order_by(Score.computed_at, Score.id)
        for score in session.scalars(q):
            scores[score.domain_id][method] = score
    return scores


def _sample(rows, quota: int, rng: random.Random):
    strata = defaultdict(list)
    for row in rows:
        maximum = max(row["scores"].values())
        band = 0 if maximum < 40 else (1 if maximum < 70 else 2)
        strata[row["category"], band].append(row)
    if not len(strata) <= quota <= len(rows):
        raise ValueError(f"kuota {quota} perlu berada antara {len(strata)} strata dan {len(rows)} kandidat")
    allocation = {key: 1 for key in strata}
    for _ in range(quota - len(strata)):
        key = max(
            (key for key in sorted(strata) if allocation[key] < len(strata[key])),
            key=lambda k: len(strata[k]) * (2 ** k[1]) / (allocation[k] + 1),
        )
        allocation[key] += 1
    sampled = []
    for key, members in sorted(strata.items()):
        for row in rng.sample(members, allocation[key]):
            sampled.append(dict(
                row, score_band=("rendah", "sedang", "tinggi")[key[1]],
                stratum_population=len(members), stratum_sample=allocation[key],
            ))
    return sampled


def make_cohort(session, identities, categories, boundaries, size: int, seed: int, period: str = "all"):
    scores = scores_for(session, identities)
    partitions = {phase: [] for phase in PHASES}
    counts = {phase: dict(candidates=0, group_overlap=0, missing_scores=0) for phase in PHASES}
    group_phase = {}
    start, _, cutoff, end = boundaries
    active_phases = PHASES if period == "all" else (PHASES[:2] if period == "1" else PHASES[2:])
    q = select(Domain).where(
        Domain.is_candidate.is_(True), Domain.first_seen_at < (cutoff if period == "1" else end),
    ).order_by(Domain.first_seen_at, Domain.id)
    for domain in session.scalars(q):
        seen = as_utc(domain.first_seen_at)
        phase = next((p for p, limit in zip(PHASES, boundaries[1:]) if seen < limit), None)
        extracted = _EXTRACT(domain.domain)
        group = extracted.top_domain_under_public_suffix or domain.domain
        first = group_phase.setdefault(group, "before" if seen < start else phase)
        if seen < start or phase not in active_phases:
            continue
        stats = counts[phase]
        stats["candidates"] += 1
        if first != phase:
            stats["group_overlap"] += 1
            continue
        values = scores.get(domain.id, {})
        if not all(method in values for method in METHODS):
            stats["missing_scores"] += 1
            continue
        rule_us = json.loads(values["rule"].details_json or "{}").get("duration_us")
        partitions[phase].append({
            "id": domain.id, "fqdn": domain.domain, "group": group,
            "first_seen_at": seen.isoformat(), "phase": phase,
            "category": categories.get(domain.matched_target_id, "lainnya"),
            "scores": {method: values[method].score for method in METHODS},
            "duration_ms": {
                method: (
                    rule_us / 1000 if method == "rule" and rule_us is not None
                    else values[method].duration_ms
                )
                for method in METHODS
            },
        })
    rng = random.Random(seed)
    quarter = size // 4
    rows = []
    for phase, quota in zip(PHASES, (quarter, quarter, size - 2 * quarter)):
        if phase not in active_phases:
            continue
        rows.extend(_sample(partitions[phase], quota, rng))
        counts[phase]["complete_scores"] = len(partitions[phase])
        counts[phase]["sampled"] = quota
    return dict(
        boundaries=[b.isoformat() for b in boundaries], identities=identities,
        seed=seed, size=size, period=period, coverage={p: counts[p] for p in active_phases}, rows=rows,
    )


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path: Path, fields, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def label_sheet(cohort, path: Path, seed: int) -> None:
    rows = sorted(cohort["rows"], key=lambda row: row["id"])
    random.Random(seed).shuffle(rows)
    write_csv(
        path, ("id", "fqdn", "label", "reason"),
        (dict(id=r["id"], fqdn=r["fqdn"], label="", reason="") for r in rows),
    )


def comparison_sheet(cohort, path: Path) -> None:
    write_csv(path, ("id", "fqdn"), (
        dict(id=r["id"], fqdn=r["fqdn"]) for r in cohort["rows"] if r["phase"] == "test"
    ))


def evidence_sheet(session, cohort, path: Path) -> None:
    ids = {r["id"] for r in cohort["rows"]}
    latest, first_form, screenshots = {}, {}, {}
    q = select(Verification).where(Verification.domain_id.in_(ids)).order_by(
        Verification.checked_at, Verification.id,
    )
    for row in session.scalars(q):
        latest[row.domain_id] = row
        if row.login_form:
            first_form.setdefault(row.domain_id, row)
        if row.screenshot_path:
            screenshots[row.domain_id] = row
    fields = ("id", "record", "checked_at", "dns_resolves", "http_status", "login_form", "screenshot_path")
    write_csv(path, fields, (
        dict(id=domain_id, record=label, checked_at=as_utc(row.checked_at).isoformat(),
             dns_resolves=row.dns_resolves, http_status=row.http_status,
             login_form=row.login_form, screenshot_path=row.screenshot_path)
        for label, selection in (
            ("latest", latest), ("first_login_form", first_form), ("latest_screenshot", screenshots)
        )
        for domain_id, row in sorted(selection.items())
    ))


def main() -> None:
    p = argparse.ArgumentParser(description="Bekukan kohor dan buat tabel untuk dua pelabel independen.")
    for name in ("start", "train-end", "cutoff", "end"):
        p.add_argument("--" + name, required=True, type=utc_timestamp)
    p.add_argument("--size", type=int, default=800)
    p.add_argument("--pilot", action="store_true", help="izinkan periode dan sampel kecil untuk uji coba")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--period", choices=("1", "2", "all"), default="all")
    p.add_argument("--embedding-model")
    p.add_argument("--llm-model")
    p.add_argument("--llm-provider")
    p.add_argument("--prompt-version")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    boundaries = (args.start, args.train_end, args.cutoff, args.end)
    if not args.start < args.train_end < args.cutoff < args.end:
        p.error("urutan wajib start < train-end < cutoff < end")
    if args.size < 4 or not args.pilot and (
        not 500 <= args.size <= 1000 or args.end - args.start < timedelta(days=60)
    ):
        p.error("gunakan 500–1000 sampel dan minimal 60 hari, atau --pilot untuk uji coba")
    if args.out.exists():
        p.error("gunakan direktori keluaran baru agar kohor yang sudah dibekukan tetap utuh")
    settings = get_settings()
    identities = {
        "rule": ["", "", ""],
        "embedding": ["", args.embedding_model or settings.embedding_model, ""],
        "llm": [
            args.llm_provider or settings.llm_provider, args.llm_model or settings.llm_model,
            args.prompt_version or settings.prompt_version,
        ],
    }
    categories = {t.target_id: t.kategori for t in load_targets(settings.targets_path)}
    targets_sha256 = hashlib.sha256(Path(settings.targets_path).read_bytes()).hexdigest()
    with create_session_factory(settings.db_url, create=False)() as session:
        try:
            cohort = make_cohort(
                session, identities, categories, boundaries, args.size, args.seed, args.period,
            )
        except ValueError as exc:
            p.error(str(exc))
        evidence_sheet(session, cohort, args.out / "bukti-kandidat.csv")
    cohort["pilot"] = args.pilot
    cohort["targets_sha256"] = targets_sha256
    write_json(args.out / "cohort.json", cohort)
    label_sheet(cohort, args.out / "pelabel-1.csv", args.seed)
    label_sheet(cohort, args.out / "pelabel-2.csv", args.seed + 1)
    if args.period != "1":
        comparison_sheet(cohort, args.out / "domainlynx-input.csv")
    print(json.dumps(cohort["coverage"], indent=2))


if __name__ == "__main__":
    main()
