"""Skema basis data (spesifikasi bagian 8) dan lapisan penyimpanan.

Seluruh tabel dibuat sejak awal — termasuk kolom metadata pengukuran
(``duration_ms``, ``provider``, ``model_id``, ``prompt_version``) pada tabel
``scores`` yang wajib ada sejak awal agar tidak perlu migrasi + pengukuran
ulang di tahap berikutnya.

Akses serentak: banyak proses menyentuh basis data yang sama (ingest, penilai,
verifikator, dasbor). Karena itu WAL diaktifkan dan ``busy_timeout`` diset —
pembaca tidak lagi gagal seketika saat ada penulis.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    func,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

SQLITE_BUSY_TIMEOUT_MS = 30_000


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    """Jadikan datetime sadar-zona (UTC).

    SQLite tidak menyimpan offset zona waktu: ``DateTime(timezone=True)``
    menulis nilai UTC lalu **mengembalikannya sebagai naive**. Mengurangkan
    nilai itu dengan hasil ``utcnow()`` yang sadar-zona melempar TypeError,
    dan pernah mematikan seluruh proses ingest saat restart. Semua pembacaan
    kolom waktu dari basis data harus melewati fungsi ini.
    """
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class Base(DeclarativeBase):
    pass


class Certificate(Base):
    __tablename__ = "certificates"
    __table_args__ = (UniqueConstraint("serial_hash", name="uq_cert_serial_hash"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    log_id: Mapped[str] = mapped_column(String(64), index=True)
    entry_index: Mapped[int] = mapped_column(Integer)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    not_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issuer: Mapped[str] = mapped_column(Text)
    serial_hash: Mapped[str] = mapped_column(String(64))


class Domain(Base):
    __tablename__ = "domains"
    __table_args__ = (UniqueConstraint("domain", name="uq_domain_domain"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    domain: Mapped[str] = mapped_column(String(255), index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ct_logged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    certificate_id: Mapped[int] = mapped_column(ForeignKey("certificates.id"))
    is_candidate: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    matched_target_id: Mapped[str | None] = mapped_column(String(100), index=True)
    # Alasan penyaring meloloskan domain ini (token:.., fuzzy_domain:.., ..).
    filter_reason: Mapped[str | None] = mapped_column(String(120))
    # Diisi bila penyaringan ulang mencoret domain sebagai positif palsu.
    filtered_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    filtered_out_reason: Mapped[str | None] = mapped_column(String(120))


class Score(Base):
    """Skor ketiga penilai — disimpan TERPISAH per penilai (scorer).

    Satu domain dapat punya banyak baris untuk penilai yang sama bila dinilai
    ulang memakai model/prompt berbeda (perintah ``rescore``); kunci uniknya
    menyertakan identitas penyedia, model, dan versi prompt.
    """

    __tablename__ = "scores"
    __table_args__ = (
        UniqueConstraint(
            "domain_id",
            "scorer",
            "provider",
            "model_id",
            "prompt_version",
            name="uq_score_identity",
        ),
        Index("ix_scores_scorer_score", "scorer", "score"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id"), index=True)
    scorer: Mapped[str] = mapped_column(String(16))  # 'rule' | 'embedding' | 'llm'
    score: Mapped[int] = mapped_column(Integer)
    details_json: Mapped[str | None] = mapped_column(Text)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    # Wajib terisi (string kosong bila tak relevan) agar kunci unik bekerja.
    provider: Mapped[str] = mapped_column(String(64), default="")
    model_id: Mapped[str] = mapped_column(String(160), default="")
    prompt_version: Mapped[str] = mapped_column(String(32), default="")
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)


class Verification(Base):
    __tablename__ = "verifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id"), index=True)
    dns_resolves: Mapped[bool | None] = mapped_column(Boolean)
    http_status: Mapped[int | None] = mapped_column(Integer)
    login_form: Mapped[bool | None] = mapped_column(Boolean)
    screenshot_path: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Konteks tambahan untuk pelabelan manual dan Bab IV.
    ip_addresses: Mapped[str | None] = mapped_column(Text)
    final_url: Mapped[str | None] = mapped_column(Text)
    page_title: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class ProtectionCheck(Base):
    __tablename__ = "protection_checks"
    __table_args__ = (
        UniqueConstraint("domain_id", "policy_sha256", "resolver", name="uq_protection_check"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id"), index=True)
    policy_sha256: Mapped[str] = mapped_column(String(64))
    resolver: Mapped[str] = mapped_column(String(64))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BlacklistHit(Base):
    __tablename__ = "blacklist_hits"
    __table_args__ = (
        UniqueConstraint("domain_id", "source", name="uq_blacklist_domain_source"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id"), index=True)
    source: Mapped[str] = mapped_column(String(32))
    first_listed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Keunggulan waktu: jam antara kemunculan di CT dan di daftar hitam.
    lead_time_hours: Mapped[float | None] = mapped_column(Float)


class ManualLabel(Base):
    __tablename__ = "manual_labels"
    __table_args__ = (UniqueConstraint("domain_id", name="uq_label_domain"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    domain_id: Mapped[int] = mapped_column(ForeignKey("domains.id"), index=True)
    label: Mapped[str] = mapped_column(String(32))  # phishing | bukan | tidak_pasti
    reason: Mapped[str | None] = mapped_column(Text)
    labeled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LogPosition(Base):
    """Posisi entri terakhir per log agar proses dapat dilanjutkan (§6.1)."""

    __tablename__ = "log_positions"

    log_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    description: Mapped[str] = mapped_column(Text, default="")
    next_index: Mapped[int] = mapped_column(Integer)
    tree_size: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Pengendalian laju adaptif: log yang berulang kali menolak dikunjungi
    # lebih jarang, dan penaltinya bertahan lintas restart proses.
    throttle_level: Mapped[int] = mapped_column(Integer, default=0)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LLMCache(Base):
    """Cache penilaian model bahasa, berkunci identitas (spesifikasi §4.5).

    Kunci = (provider, model_id, prompt_version, domain). Mengganti model atau
    menaikkan versi prompt otomatis membuat entri lama tidak lagi terpakai.
    """

    __tablename__ = "llm_cache"
    __table_args__ = (
        UniqueConstraint(
            "provider", "model_id", "prompt_version", "domain", name="uq_llm_cache_key"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    provider: Mapped[str] = mapped_column(String(64))
    model_id: Mapped[str] = mapped_column(String(160))
    prompt_version: Mapped[str] = mapped_column(String(32))
    domain: Mapped[str] = mapped_column(String(255))
    verdict_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BlacklistPollState(Base):
    """Waktu poll terakhir tiap sumber daftar hitam."""

    __tablename__ = "blacklist_poll_state"

    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    entries_seen: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)


def create_session_factory(db_url: str, *, create: bool = True) -> sessionmaker[Session]:
    connect_args = {}
    if db_url.startswith("sqlite"):
        connect_args["timeout"] = SQLITE_BUSY_TIMEOUT_MS / 1000
    engine = create_engine(db_url, future=True, connect_args=connect_args)

    if db_url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _record):  # pragma: no cover
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    if create:
        Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False, future=True)


class Store:
    """Operasi tulis-baca yang dipakai pipa ingest.

    SQLite sinkron dipanggil dari event loop; tiap operasi berukuran mikro
    dan diserialisasi lewat lock agar aman dari banyak task log sekaligus.
    Jalur peningkatan: PostgreSQL + driver async bila volume membengkak.
    """

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory
        self._lock = asyncio.Lock()

    async def get_log_state(self, log_id: str) -> tuple[int | None, int, datetime | None]:
        """(next_index, throttle_level, cooldown_until)."""
        async with self._lock:
            with self._sf() as s:
                row = s.get(LogPosition, log_id)
                if row is None:
                    return None, 0, None
                return (
                    row.next_index,
                    row.throttle_level or 0,
                    as_utc(row.cooldown_until),
                )

    async def set_position(
        self, log_id: str, description: str, next_index: int, tree_size: int
    ) -> None:
        async with self._lock:
            with self._sf() as s, s.begin():
                row = s.get(LogPosition, log_id)
                if row is None:
                    s.add(
                        LogPosition(
                            log_id=log_id,
                            description=description,
                            next_index=next_index,
                            tree_size=tree_size,
                            updated_at=utcnow(),
                        )
                    )
                else:
                    row.description = description
                    row.next_index = next_index
                    row.tree_size = tree_size
                    row.updated_at = utcnow()

    async def set_throttle(
        self,
        log_id: str,
        throttle_level: int,
        cooldown_until: datetime | None,
        description: str = "",
    ) -> None:
        async with self._lock:
            with self._sf() as s, s.begin():
                row = s.get(LogPosition, log_id)
                if row is None:
                    # Log yang ditolak SEBELUM checkpoint pertama berhasil
                    # dibaca belum punya baris posisi; tanpa ini penaltinya
                    # hilang dan restart langsung menghantam log itu lagi.
                    s.add(
                        LogPosition(
                            log_id=log_id,
                            description=description,
                            next_index=0,
                            tree_size=0,
                            updated_at=utcnow(),
                            throttle_level=throttle_level,
                            cooldown_until=cooldown_until,
                        )
                    )
                    return
                row.throttle_level = throttle_level
                row.cooldown_until = cooldown_until

    async def add_candidate(
        self,
        *,
        log_id: str,
        entry_index: int,
        domain: str,
        matched_target_id: str | None,
        filter_reason: str | None,
        issuer: str,
        serial_hash: str,
        not_before: datetime | None,
        not_after: datetime | None,
        ct_logged_at: datetime | None = None,
    ) -> bool:
        """Simpan sertifikat + domain kandidat. True bila domain baru."""
        async with self._lock:
            with self._sf() as s, s.begin():
                cert = s.scalar(
                    select(Certificate).where(Certificate.serial_hash == serial_hash)
                )
                if cert is None:
                    cert = Certificate(
                        log_id=log_id,
                        entry_index=entry_index,
                        seen_at=utcnow(),
                        not_before=not_before,
                        not_after=not_after,
                        issuer=issuer,
                        serial_hash=serial_hash,
                    )
                    s.add(cert)
                    s.flush()

                existing = s.scalar(select(Domain).where(Domain.domain == domain))
                if existing is not None:
                    previous = as_utc(existing.ct_logged_at)
                    if ct_logged_at is not None and (previous is None or ct_logged_at < previous):
                        existing.ct_logged_at = ct_logged_at
                    return False  # duplikat — pertahankan first_seen_at yang lama
                s.add(
                    Domain(
                        domain=domain,
                        first_seen_at=utcnow(),
                        ct_logged_at=ct_logged_at,
                        certificate_id=cert.id,
                        is_candidate=True,
                        matched_target_id=matched_target_id,
                        filter_reason=filter_reason,
                    )
                )
                return True


def save_score(
    session: Session,
    *,
    domain_id: int,
    scorer: str,
    score: int,
    details: dict | None,
    duration_ms: int,
    provider: str = "",
    model_id: str = "",
    prompt_version: str = "",
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
) -> None:
    """Simpan/segarkan satu baris skor (upsert menurut kunci identitas)."""
    existing = session.scalar(
        select(Score).where(
            Score.domain_id == domain_id,
            Score.scorer == scorer,
            Score.provider == provider,
            Score.model_id == model_id,
            Score.prompt_version == prompt_version,
        )
    )
    payload = json.dumps(details, ensure_ascii=False) if details is not None else None
    if existing is None:
        session.add(
            Score(
                domain_id=domain_id,
                scorer=scorer,
                score=score,
                details_json=payload,
                computed_at=utcnow(),
                duration_ms=duration_ms,
                provider=provider,
                model_id=model_id,
                prompt_version=prompt_version,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )
        )
    else:
        existing.score = score
        existing.details_json = payload
        existing.computed_at = utcnow()
        existing.duration_ms = duration_ms
        existing.prompt_tokens = prompt_tokens
        existing.completion_tokens = completion_tokens


def count_scores(session: Session, scorer: str) -> int:
    return session.scalar(
        select(func.count(Score.id)).where(Score.scorer == scorer)
    ) or 0
