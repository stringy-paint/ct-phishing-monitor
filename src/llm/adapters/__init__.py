"""Adaptor penyedia model bahasa (spesifikasi bagian 4.4).

Pabrik di sini adalah SATU-SATUNYA tempat identitas penyedia dipilih. Modul
lain memanggil ``buat_provider()`` dan hanya melihat antarmuka
``LLMProvider``.
"""

from __future__ import annotations

from src.config import get_settings
from src.llm.base import LLMProvider

ADAPTOR_TERSEDIA = ("openai_compatible", "ollama_native", "gemini", "anthropic")


def buat_provider(
    provider: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    prompt_version: str | None = None,
) -> LLMProvider:
    settings = get_settings()
    nama = (provider or settings.llm_provider).strip().lower()

    if nama == "openai_compatible":
        from src.llm.adapters.openai_compatible import OpenAICompatibleProvider

        return OpenAICompatibleProvider(
            base_url=base_url or settings.llm_base_url,
            api_key=api_key or settings.llm_api_key,
            model=model or settings.llm_model,
            prompt_version=prompt_version or settings.prompt_version,
        )

    if nama in ADAPTOR_TERSEDIA:
        raise NotImplementedError(
            f"Adaptor {nama!r} belum diimplementasikan. Sebagian besar server "
            "model swakelola menyediakan antarmuka kompatibel OpenAI — coba "
            "LLM_PROVIDER=openai_compatible dengan LLM_BASE_URL yang sesuai."
        )

    raise ValueError(
        f"LLM_PROVIDER={nama!r} tidak dikenal. Pilihan: {', '.join(ADAPTOR_TERSEDIA)}"
    )
