"""Migrasi skema yang aman terhadap data yang sudah terkumpul.

    python -m src.migrate            # jalankan migrasi
    python -m src.migrate --dry-run  # tampilkan rencana saja

Prinsip:

* **Tidak ada data yang dihapus.** Kolom baru ditambahkan lewat
  ``ALTER TABLE ... ADD COLUMN`` (SQLite mengizinkan penambahan kolom nullable
  tanpa menulis ulang tabel), tabel baru dibuat lewat ``create_all``.
* **Idempoten.** Menjalankan berkali-kali aman; kolom yang sudah ada dilewati.
* **Cadangan otomatis** dibuat di ``data/backups/`` sebelum perubahan apa pun.
* Satu-satunya operasi yang membangun ulang tabel adalah penambahan kunci unik
  pada ``scores`` — dan itu hanya dilakukan bila tabelnya masih kosong.
  Bila sudah berisi skor, tabel dibiarkan apa adanya dan peringatan dicetak.
"""

from __future__ import annotations

import argparse
import shutil
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

from src.config import get_settings
from src.db import Base, SQLITE_BUSY_TIMEOUT_MS

# Kolom yang mungkin belum ada pada basis data lama -> definisi SQL-nya.
ADDED_COLUMNS: dict[str, dict[str, str]] = {
    "domains": {
        "ct_logged_at": "DATETIME",
        "filter_reason": "VARCHAR(120)",
        "filtered_out_at": "DATETIME",
        "filtered_out_reason": "VARCHAR(120)",
    },
    "verifications": {
        "login_form": "BOOLEAN",
        "ip_addresses": "TEXT",
        "final_url": "TEXT",
        "page_title": "TEXT",
        "error": "TEXT",
        "duration_ms": "INTEGER",
    },
    "blacklist_hits": {
        "lead_time_hours": "FLOAT",
    },
    "log_positions": {
        "throttle_level": "INTEGER DEFAULT 0",
        "cooldown_until": "DATETIME",
    },
}

ADDED_INDEXES: list[tuple[str, str, str]] = [
    ("ix_domains_is_candidate", "domains", "is_candidate"),
    ("ix_scores_scorer_score", "scores", "scorer, score"),
]


def _sqlite_path(db_url: str) -> Path | None:
    if not db_url.startswith("sqlite"):
        return None
    return Path(db_url.split("///", 1)[1])


def backup(db_url: str) -> Path | None:
    path = _sqlite_path(db_url)
    if path is None or not path.exists():
        return None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    dest = path.parent / "backups" / f"{path.stem}-{stamp}{path.suffix}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    # WAL di-checkpoint dulu agar salinan berisi seluruh transaksi.
    engine = create_engine(db_url, future=True)
    with engine.connect() as conn:
        conn.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
    engine.dispose()
    shutil.copy2(path, dest)
    return dest


def migrate(db_url: str, dry_run: bool = False) -> list[str]:
    actions: list[str] = []
    engine = create_engine(
        db_url, future=True, connect_args={"timeout": SQLITE_BUSY_TIMEOUT_MS / 1000}
    )
    insp = inspect(engine)
    existing_tables = set(insp.get_table_names())

    with engine.begin() as conn:
        conn.exec_driver_sql(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")

        for table, columns in ADDED_COLUMNS.items():
            if table not in existing_tables:
                continue  # akan dibuat utuh oleh create_all
            have = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in columns.items():
                if name in have:
                    continue
                actions.append(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                if not dry_run:
                    conn.exec_driver_sql(
                        f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"
                    )

        # scores: kunci unik identitas hanya bisa dipasang saat tabel kosong.
        if "scores" in existing_tables:
            n = conn.exec_driver_sql("SELECT COUNT(*) FROM scores").scalar_one()
            uniques = {u["name"] for u in insp.get_unique_constraints("scores")}
            if "uq_score_identity" not in uniques:
                if n == 0:
                    actions.append("DROP TABLE scores (kosong) lalu buat ulang")
                    if not dry_run:
                        conn.exec_driver_sql("DROP TABLE scores")
                        existing_tables.discard("scores")
                else:
                    actions.append(
                        f"LEWATI pembuatan ulang scores: berisi {n} baris — "
                        "kunci unik identitas tidak dipasang"
                    )

    # Tabel baru (llm_cache, blacklist_poll_state, scores bila didrop).
    # create_all MENULIS ke basis data, jadi harus ikut dilewati saat dry-run —
    # kalau tidak, "hanya menampilkan rencana" justru mengubah skema, dan
    # melakukannya tanpa cadangan (cadangan hanya dibuat di jalur non-dry-run).
    if not dry_run:
        Base.metadata.create_all(engine)
    kurang = sorted(set(Base.metadata.tables) - set(inspect(engine).get_table_names()))
    actions.append(
        f"create_all: membuat tabel {', '.join(kurang)}" if kurang
        else "create_all: semua tabel sudah ada"
    )

    with engine.begin() as conn:
        for name, table, cols in ADDED_INDEXES:
            actions.append(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols})")
            if not dry_run:
                conn.exec_driver_sql(
                    f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({cols})"
                )

    engine.dispose()
    return actions


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrasi skema tanpa merusak data")
    parser.add_argument("--dry-run", action="store_true", help="tampilkan rencana saja")
    args = parser.parse_args()

    settings = get_settings()
    print(f"Basis data: {settings.db_url}")

    if not args.dry_run:
        dest = backup(settings.db_url)
        print(f"Cadangan  : {dest or '(tidak ada berkas untuk dicadangkan)'}")

    actions = migrate(settings.db_url, dry_run=args.dry_run)
    print("\nTindakan:" if actions else "\nTidak ada perubahan.")
    for a in actions:
        print(f"  - {a}")
    if args.dry_run:
        print("\n(dry-run: tidak ada yang benar-benar diubah)")


if __name__ == "__main__":
    main()
