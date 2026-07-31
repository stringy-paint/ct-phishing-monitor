"""Kueri bersama untuk dasbor, pelabelan, dan ekspor.

Dipisahkan dari lapisan HTTP agar dapat diuji tanpa menjalankan server, dan
agar ekspor CSV memakai definisi yang persis sama dengan yang tampil di layar.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.db import (
    BlacklistHit,
    Certificate,
    Domain,
    ManualLabel,
    Score,
    Verification,
)

SCORERS = ("rule", "embedding", "llm")


@dataclass
class ScoreView:
    scorer: str
    score: int
    details: dict
    duration_ms: int | None
    provider: str
    model_id: str
    prompt_version: str


@dataclass
class CandidateView:
    id: int
    domain: str
    target_id: str | None
    filter_reason: str | None
    first_seen_at: datetime | None
    issuer: str | None
    not_before: datetime | None
    not_after: datetime | None
    scores: dict[str, ScoreView] = field(default_factory=dict)
    verification: Verification | None = None
    blacklist: list[BlacklistHit] = field(default_factory=list)
    label: ManualLabel | None = None

    def score_of(self, scorer: str) -> int | None:
        v = self.scores.get(scorer)
        return None if v is None else v.score

    @property
    def max_score(self) -> int:
        vals = [v.score for v in self.scores.values()]
        return max(vals) if vals else 0


def latest_verification_subq():
    return (
        select(
            Verification.domain_id,
            func.max(Verification.checked_at).label("terakhir"),
        )
        .group_by(Verification.domain_id)
        .subquery()
    )


def best_score_subq(scorer: str):
    """Skor tertinggi per domain untuk satu penilai.

    Penilai C dapat punya banyak baris (model berbeda) — untuk pengurutan
    dipakai yang tertinggi; halaman detail tetap menampilkan semuanya.
    Baris ``belum_dinilai`` (skor -1) dikecualikan agar tidak dianggap
    sebagai penilaian bernilai nol.
    """
    return (
        select(
            Score.domain_id.label("domain_id"),
            func.max(Score.score).label("skor"),
        )
        .where(Score.scorer == scorer, Score.score >= 0)
        .group_by(Score.domain_id)
        .subquery()
    )


def list_candidates(
    session: Session,
    *,
    sort_by: str = "rule",
    target: str | None = None,
    min_score: int = 0,
    label: str | None = None,
    only_live: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[CandidateView], int]:
    rule_s = best_score_subq("rule")
    emb_s = best_score_subq("embedding")
    llm_s = best_score_subq("llm")

    q = (
        select(
            Domain,
            Certificate,
            func.coalesce(rule_s.c.skor, -1),
            func.coalesce(emb_s.c.skor, -1),
            func.coalesce(llm_s.c.skor, -1),
        )
        .join(Certificate, Domain.certificate_id == Certificate.id)
        .join(rule_s, rule_s.c.domain_id == Domain.id, isouter=True)
        .join(emb_s, emb_s.c.domain_id == Domain.id, isouter=True)
        .join(llm_s, llm_s.c.domain_id == Domain.id, isouter=True)
        .where(Domain.is_candidate.is_(True))
    )

    if target:
        q = q.where(Domain.matched_target_id == target)
    if label == "belum":
        sudah = select(ManualLabel.domain_id)
        q = q.where(Domain.id.notin_(sudah))
    elif label:
        berlabel = select(ManualLabel.domain_id).where(ManualLabel.label == label)
        q = q.where(Domain.id.in_(berlabel))
    if only_live:
        hidup = select(Verification.domain_id).where(
            Verification.http_status.isnot(None),
            Verification.http_status >= 200,
            Verification.http_status < 400,
        )
        q = q.where(Domain.id.in_(hidup))

    kolom = {"rule": rule_s.c.skor, "embedding": emb_s.c.skor, "llm": llm_s.c.skor}
    if sort_by in kolom:
        q = q.where(func.coalesce(kolom[sort_by], -1) >= min_score)
        q = q.order_by(func.coalesce(kolom[sort_by], -1).desc(), Domain.first_seen_at.desc())
    else:
        q = q.order_by(Domain.first_seen_at.desc())

    total = session.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = session.execute(q.limit(limit).offset(offset)).all()

    ids = [r[0].id for r in rows]
    views = [_build_view(r[0], r[1]) for r in rows]
    _attach(session, views, ids)
    return views, total


def get_candidate(session: Session, domain_id: int) -> CandidateView | None:
    row = session.execute(
        select(Domain, Certificate)
        .join(Certificate, Domain.certificate_id == Certificate.id)
        .where(Domain.id == domain_id)
    ).first()
    if row is None:
        return None
    view = _build_view(row[0], row[1])
    _attach(session, [view], [domain_id])
    return view


def _build_view(d: Domain, c: Certificate) -> CandidateView:
    return CandidateView(
        id=d.id,
        domain=d.domain,
        target_id=d.matched_target_id,
        filter_reason=d.filter_reason,
        first_seen_at=d.first_seen_at,
        issuer=c.issuer,
        not_before=c.not_before,
        not_after=c.not_after,
    )


def _attach(session: Session, views: list[CandidateView], ids: list[int]) -> None:
    if not ids:
        return
    by_id = {v.id: v for v in views}

    for sc in session.scalars(
        select(Score).where(Score.domain_id.in_(ids), Score.score >= 0)
    ).all():
        v = by_id.get(sc.domain_id)
        if v is None:
            continue
        try:
            details = json.loads(sc.details_json or "{}")
        except json.JSONDecodeError:
            details = {}
        prev = v.scores.get(sc.scorer)
        if prev is None or sc.score > prev.score:
            v.scores[sc.scorer] = ScoreView(
                scorer=sc.scorer,
                score=sc.score,
                details=details,
                duration_ms=sc.duration_ms,
                provider=sc.provider or "",
                model_id=sc.model_id or "",
                prompt_version=sc.prompt_version or "",
            )

    for ver in session.scalars(
        select(Verification)
        .where(Verification.domain_id.in_(ids))
        .order_by(Verification.checked_at.asc())
    ).all():
        if (v := by_id.get(ver.domain_id)) is not None:
            v.verification = ver  # yang terakhir menang

    for hit in session.scalars(
        select(BlacklistHit).where(BlacklistHit.domain_id.in_(ids))
    ).all():
        if (v := by_id.get(hit.domain_id)) is not None:
            v.blacklist.append(hit)

    for lab in session.scalars(
        select(ManualLabel).where(ManualLabel.domain_id.in_(ids))
    ).all():
        if (v := by_id.get(lab.domain_id)) is not None:
            v.label = lab


def target_list(session: Session) -> list[tuple[str, int]]:
    rows = session.execute(
        select(Domain.matched_target_id, func.count(Domain.id))
        .where(Domain.is_candidate.is_(True))
        .group_by(Domain.matched_target_id)
        .order_by(func.count(Domain.id).desc())
    ).all()
    return [(t or "(tanpa target)", n) for t, n in rows]


def ringkasan(session: Session) -> dict:
    total = session.scalar(
        select(func.count(Domain.id)).where(Domain.is_candidate.is_(True))
    ) or 0
    tersaring = session.scalar(
        select(func.count(Domain.id)).where(Domain.is_candidate.is_(False))
    ) or 0
    # Baris belum_dinilai (skor -1) tidak dihitung sebagai hasil penilaian.
    per_scorer = {
        s: session.scalar(
            select(func.count(Score.id)).where(Score.scorer == s, Score.score >= 0)
        )
        or 0
        for s in SCORERS
    }
    belum_dinilai = session.scalar(
        select(func.count(Score.id)).where(Score.score < 0)
    ) or 0
    diverifikasi = session.scalar(
        select(func.count(func.distinct(Verification.domain_id)))
    ) or 0
    hidup = session.scalar(
        select(func.count(func.distinct(Verification.domain_id))).where(
            Verification.http_status >= 200, Verification.http_status < 400
        )
    ) or 0
    berlabel = session.scalar(select(func.count(ManualLabel.id))) or 0
    di_daftar_hitam = session.scalar(
        select(func.count(func.distinct(BlacklistHit.domain_id)))
    ) or 0
    return {
        "kandidat": total,
        "tersaring_keluar": tersaring,
        "skor": per_scorer,
        "belum_dinilai": belum_dinilai,
        "diverifikasi": diverifikasi,
        "hidup": hidup,
        "berlabel": berlabel,
        "daftar_hitam": di_daftar_hitam,
    }
