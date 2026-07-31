"""Konfigurasi terpusat lewat variabel lingkungan / berkas .env.

Semua modul membaca pengaturan dari sini — tidak ada nilai operasional
yang ditulis tetap di kode (spesifikasi bagian 4.3 dan 6.1). Khususnya:
identitas penyedia model bahasa HANYA muncul di sini dan di modul adaptor.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Basis data ---
    db_url: str = "sqlite:///data/ct.sqlite3"

    # --- Pipa data CT (Tahap 1) ---
    ct_log_list_url: str = "https://www.gstatic.com/ct/log_list/v3/log_list.json"
    targets_path: str = "data/targets.yaml"
    ingest_poll_seconds: int = 30
    ingest_max_entries_per_poll: int = 8192
    ingest_max_tiles_per_cycle: int = 32
    ingest_backfill_tiles: int = 2
    ingest_max_concurrent_logs: int = 8

    # --- Batas etika / jaringan (spesifikasi bagian 11) ---
    http_timeout_s: float = 30.0
    rate_limit_rps: float = 2.0
    rate_limit_burst: int = 4
    rate_limit_max_sleep_s: float = 60.0
    rate_limit_min_rps: float = 0.2
    user_agent: str = "ct-phishing-monitor/0.1 (penelitian akademik)"

    log_level: str = "INFO"

    # --- Verifikasi pasif (Tahap 3) ---
    verify_max_concurrency: int = 4
    verify_timeout_s: float = 20.0
    verify_batch_size: int = 50
    verify_min_rule_score: int = 30
    verify_recheck_days: int = 7
    screenshot_dir: str = "data/screenshots"
    screenshot_width: int = 1280
    screenshot_height: int = 800

    # --- Daftar hitam (Tahap 3) ---
    openphish_url: str = "https://openphish.com/feed.txt"
    # PhishTank menutup unduhan anonim; daftarkan aplikasi untuk memperoleh
    # app key lalu isi PHISHTANK_APP_KEY. Tanpa itu sumber ini dilewati.
    phishtank_app_key: str = ""
    phishtank_url: str = ""
    urlhaus_url: str = "https://urlhaus.abuse.ch/downloads/text_online/"
    urlhaus_auth_key: str = ""
    gsb_api_key: str = ""
    gsb_api_version: str = "v5"
    blacklist_poll_hours: int = 24

    # --- Penilai B: embedding semantik (Tahap 4) ---
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_batch_size: int = 64
    embedding_cache_dir: str = "data/models"
    # Kosongkan untuk memilih otomatis (sentence_transformers lalu fastembed).
    embedding_backend: str = ""

    # --- Penilai C: model bahasa (Tahap 5) ---
    # Pilihan: openai_compatible | ollama_native | gemini | anthropic
    llm_provider: str = "openai_compatible"
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "qwen3-nothink"
    llm_timeout_s: float = 120.0
    llm_max_retries: int = 3
    llm_batch_size: int = 10
    llm_max_concurrency: int = 2
    llm_temperature: float = 0.0
    prompt_version: str = "v1"

    # --- Dasbor ---
    dashboard_host: str = "127.0.0.1"
    dashboard_port: int = 8000
    export_dir: str = "data/exports"


@lru_cache
def get_settings() -> Settings:
    return Settings()
