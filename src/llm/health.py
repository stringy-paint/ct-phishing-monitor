"""Periksa kesiapan penyedia model bahasa.

    python -m src.llm.health

Inilah satu-satunya langkah yang perlu dijalankan setelah mengganti
``LLM_BASE_URL``, ``LLM_API_KEY``, dan ``LLM_MODEL`` di ``.env`` ketika API
kampus tersedia. Tidak ada kode yang perlu disentuh.
"""

from __future__ import annotations

import asyncio

from src.config import get_settings
from src.llm.adapters import buat_provider


async def main_async() -> int:
    settings = get_settings()
    print("Konfigurasi aktif (dari .env):")
    print(f"  LLM_PROVIDER   = {settings.llm_provider}")
    print(f"  LLM_BASE_URL   = {settings.llm_base_url}")
    print(f"  LLM_MODEL      = {settings.llm_model}")
    print(f"  PROMPT_VERSION = {settings.prompt_version}")
    print(f"  LLM_API_KEY    = {'(terisi)' if settings.llm_api_key else '(kosong)'}")

    try:
        provider = buat_provider()
    except Exception as exc:
        print(f"\nGAGAL membuat adaptor: {exc}")
        return 2

    print(f"\nMenghubungi {provider.name} / {provider.model_id} ...")
    ok = await provider.health_check()
    if ok:
        print("OK — penyedia dapat dihubungi.")
        return 0
    print("GAGAL — penyedia tidak merespons. Periksa alamat, kunci, dan nama model.")
    return 1


def main() -> None:
    raise SystemExit(asyncio.run(main_async()))


if __name__ == "__main__":
    main()
