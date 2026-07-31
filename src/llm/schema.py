"""Validasi keluaran model (spesifikasi bagian 4.5).

Model lokal sering menghasilkan JSON yang tidak sempurna: dibungkus pagar
``` ```json, didahului kalimat pengantar, atau disertai blok ``<think>``.
Modul ini membersihkan lalu memvalidasi dengan pydantic.
"""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field, ValidationError, field_validator

# Blok penalaran. Varian "qwen3-nothink" tidak menghasilkannya, tetapi model
# kampus nanti bisa berperilaku lain — jadi tetap dibuang secara defensif.
_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_THINK_TERBUKA_RE = re.compile(r"<think>.*", re.DOTALL | re.IGNORECASE)
_PAGAR_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


class DomainVerdict(BaseModel):
    domain: str
    skor: int = Field(ge=0, le=100)
    institusi: str | None = None
    alasan: str = ""

    @field_validator("institusi", mode="before")
    @classmethod
    def _kosong_jadi_none(cls, v):
        if isinstance(v, str) and v.strip().lower() in {"", "null", "none", "-", "tidak ada"}:
            return None
        return v

    @field_validator("skor", mode="before")
    @classmethod
    def _paksa_int(cls, v):
        if isinstance(v, str):
            m = re.search(r"\d+", v)
            if m:
                return int(m.group())
        if isinstance(v, float):
            return round(v)
        return v


def bersihkan(teks: str) -> str:
    teks = _THINK_RE.sub("", teks)
    teks = _THINK_TERBUKA_RE.sub("", teks)  # blok <think> tanpa penutup
    teks = _PAGAR_RE.sub("", teks.strip())
    return teks.strip()


def ekstrak_json_array(teks: str) -> str | None:
    """Ambil array JSON pertama yang seimbang kurung sikunya."""
    teks = bersihkan(teks)
    mulai = teks.find("[")
    if mulai == -1:
        # Kadang model membalas satu objek saja, bukan array.
        mulai_obj = teks.find("{")
        if mulai_obj == -1:
            return None
        potongan = _potong_seimbang(teks, mulai_obj, "{", "}")
        return f"[{potongan}]" if potongan else None
    return _potong_seimbang(teks, mulai, "[", "]")


def _potong_seimbang(teks: str, mulai: int, buka: str, tutup: str) -> str | None:
    kedalaman = 0
    dalam_string = False
    escape = False
    for i in range(mulai, len(teks)):
        c = teks[i]
        if escape:
            escape = False
            continue
        if c == "\\":
            escape = True
            continue
        if c == '"':
            dalam_string = not dalam_string
            continue
        if dalam_string:
            continue
        if c == buka:
            kedalaman += 1
        elif c == tutup:
            kedalaman -= 1
            if kedalaman == 0:
                return teks[mulai : i + 1]
    return None


def parse_verdicts(teks: str) -> list[DomainVerdict]:
    """Kembalikan daftar verdict yang lolos validasi.

    Melempar ``ValueError`` bila tidak ada JSON yang dapat diselamatkan —
    pemanggil akan mencoba ulang dengan instruksi lebih tegas.
    """
    potongan = ekstrak_json_array(teks)
    if potongan is None:
        raise ValueError("tidak ada array/objek JSON dalam balasan")
    try:
        data = json.loads(potongan)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON tidak sah: {exc}") from exc
    if not isinstance(data, list):
        raise ValueError(f"harusnya array, dapat {type(data).__name__}")

    hasil: list[DomainVerdict] = []
    galat: list[str] = []
    for item in data:
        try:
            hasil.append(DomainVerdict.model_validate(item))
        except ValidationError as exc:
            galat.append(str(exc)[:150])
    if not hasil:
        raise ValueError(f"tidak ada entri sah; contoh galat: {galat[:2]}")
    return hasil
