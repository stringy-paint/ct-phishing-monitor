"""Adaptor untuk API kompatibel OpenAI (spesifikasi bagian 4.4).

Satu adaptor ini melayani: server kampus (vLLM, LM Studio, llama.cpp, TGI),
Ollama lewat ``/v1``, Groq, Cerebras, Mistral, OpenRouter. Berpindah di
antaranya hanya mengubah ``LLM_BASE_URL``, ``LLM_API_KEY``, dan ``LLM_MODEL``.

Catatan: adaptor ini memakai ``httpx`` langsung, bukan penjaga etika
``src/ethics.py``. Alasannya disengaja dan penting — penjaga itu melarang
metode selain GET dan memblokir tujuan jaringan lokal, sedangkan pemanggilan
model memerlukan POST dan justru sering menuju ``localhost:11434``. Batas
etika bagian 11 mengatur **pengamatan terhadap situs yang diteliti**, bukan
pemanggilan alat analisis milik sendiri. Karena itu jalur ini dipisahkan
secara eksplisit, dan tidak boleh dipakai untuk mengambil situs mana pun.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time

import httpx

from src.config import get_settings
from src.llm.base import BELUM_DINILAI, LLMVerdict
from src.llm.schema import parse_verdicts

logger = logging.getLogger("llm")

INSTRUKSI_TEGAS = (
    "\n\nPERINGATAN: balasan sebelumnya tidak dapat diurai. Balas HANYA array "
    "JSON yang sah. Jangan menulis kalimat pembuka, penutup, penjelasan, "
    "pagar kode, atau tag apa pun. Karakter pertama balasanmu harus '[' dan "
    "karakter terakhir harus ']'."
)


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(
        self, *, base_url: str, api_key: str, model: str, prompt_version: str
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key or "kosong"
        self.model_id = model
        self.prompt_version = prompt_version
        settings = get_settings()
        self._timeout = settings.llm_timeout_s
        self._max_retries = settings.llm_max_retries
        self._temperature = settings.llm_temperature

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
        )

    async def health_check(self) -> bool:
        try:
            async with self._client() as c:
                resp = await c.get("/models")
                if resp.status_code == 200:
                    return True
                # Sebagian server tidak menyediakan /models; coba panggilan nyata.
                resp = await c.post(
                    "/chat/completions",
                    json={
                        "model": self.model_id,
                        "messages": [{"role": "user", "content": "ping"}],
                        "max_tokens": 1,
                    },
                )
                return resp.status_code == 200
        except Exception as exc:
            logger.warning("health_check gagal: %s", exc)
            return False

    async def _panggil(self, prompt: str) -> tuple[str, int, int | None, int | None]:
        """(teks, latency_ms, prompt_tokens, completion_tokens)."""
        payload = {
            "model": self.model_id,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self._temperature,
            "stream": False,
        }
        t0 = time.perf_counter()
        async with self._client() as c:
            resp = await c.post("/chat/completions", json=payload)
            resp.raise_for_status()
            data = resp.json()
        latency = int((time.perf_counter() - t0) * 1000)
        teks = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        usage = data.get("usage") or {}
        return teks, latency, usage.get("prompt_tokens"), usage.get("completion_tokens")

    async def score_batch_prompt(
        self, prompt: str, domains: list[str]
    ) -> list[LLMVerdict]:
        """Kirim satu prompt untuk sekelompok domain, validasi, coba ulang.

        Bila seluruh percobaan gagal, semua domain dalam kelompok ditandai
        ``BELUM_DINILAI`` dan pipa TETAP berjalan (spesifikasi bagian 4.5).
        """
        galat_terakhir = "tidak diketahui"
        latency = 0
        pt = ct = None

        for percobaan in range(1, self._max_retries + 1):
            teks_prompt = prompt if percobaan == 1 else prompt + INSTRUKSI_TEGAS
            try:
                teks, latency, pt, ct = await self._panggil(teks_prompt)
            except Exception as exc:
                galat_terakhir = f"{type(exc).__name__}: {exc}"
                logger.warning(
                    "panggilan gagal (percobaan %d/%d): %s",
                    percobaan, self._max_retries, galat_terakhir,
                )
                await self._mundur(percobaan)
                continue

            try:
                verdicts = parse_verdicts(teks)
            except ValueError as exc:
                galat_terakhir = f"validasi: {exc}"
                logger.warning(
                    "keluaran tidak sah (percobaan %d/%d): %s",
                    percobaan, self._max_retries, galat_terakhir,
                )
                await self._mundur(percobaan)
                continue

            return self._petakan(verdicts, domains, latency, pt, ct)

        logger.error(
            "menyerah setelah %d percobaan (%s) — %d domain ditandai belum_dinilai",
            self._max_retries, galat_terakhir, len(domains),
        )
        return [
            self._belum_dinilai(d, galat_terakhir, latency, pt, ct) for d in domains
        ]

    async def _mundur(self, percobaan: int) -> None:
        # Jeda bertambah dengan sedikit acak agar tidak menghantam serempak.
        await asyncio.sleep(min(30.0, 2.0**percobaan) * (0.7 + random.random() * 0.6))

    def _petakan(
        self, verdicts, domains: list[str], latency: int, pt, ct
    ) -> list[LLMVerdict]:
        by_domain = {v.domain.strip().lower(): v for v in verdicts}
        per_domain_latency = max(1, latency // max(1, len(domains)))
        # Token dilaporkan per PANGGILAN, bukan per domain. Menyalin angka
        # penuh ke tiap baris akan menggandakan total token di ekspor sebesar
        # ukuran kelompok. Dibagi rata, dan sisanya dilekatkan ke baris
        # pertama supaya penjumlahannya tetap persis.
        n = max(1, len(domains))
        pt_bagi = (pt // n) if pt is not None else None
        ct_bagi = (ct // n) if ct is not None else None
        pt_sisa = (pt - pt_bagi * n) if pt is not None else 0
        ct_sisa = (ct - ct_bagi * n) if ct is not None else 0

        hasil: list[LLMVerdict] = []
        for indeks, d in enumerate(domains):
            pt_baris = (
                None if pt_bagi is None else pt_bagi + (pt_sisa if indeks == 0 else 0)
            )
            ct_baris = (
                None if ct_bagi is None else ct_bagi + (ct_sisa if indeks == 0 else 0)
            )
            v = by_domain.get(d.strip().lower())
            if v is None:
                hasil.append(
                    self._belum_dinilai(
                        d, "domain tidak ada dalam balasan model", per_domain_latency, None, None
                    )
                )
                continue
            hasil.append(
                LLMVerdict(
                    skor=v.skor,
                    institusi_tertuju=v.institusi,
                    alasan=v.alasan,
                    provider=self.name,
                    model_id=self.model_id,
                    prompt_version=self.prompt_version,
                    latency_ms=per_domain_latency,
                    prompt_tokens=pt_baris,
                    completion_tokens=ct_baris,
                    domain=d,
                )
            )
        return hasil

    def _belum_dinilai(
        self, domain: str, alasan: str, latency: int, pt, ct
    ) -> LLMVerdict:
        return LLMVerdict(
            skor=BELUM_DINILAI,
            institusi_tertuju=None,
            alasan=f"belum_dinilai: {alasan}",
            provider=self.name,
            model_id=self.model_id,
            prompt_version=self.prompt_version,
            latency_ms=latency,
            prompt_tokens=pt,
            completion_tokens=ct,
            domain=domain,
        )
