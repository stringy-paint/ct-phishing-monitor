"""Sumber daftar hitam untuk kebenaran acuan (spesifikasi bagian 6.3).

Empat sumber, dua bentuk berbeda:

* **Umpan** (OpenPhish, PhishTank, URLhaus) — diunduh utuh lalu dicocokkan
  dengan kandidat kita. PhishTank dan URLhaus menyertakan waktu pengiriman,
  OpenPhish tidak.
* **Pencarian** (Google Safe Browsing) — kandidat kita yang dikirim, bukan
  sebaliknya.

Catatan versi Safe Browsing (per Juli 2026): **v4 sudah usang** dan dukungannya
berakhir 31 Maret 2027 — di tengah/ setelah periode pengumpulan data skripsi.
Karena itu implementasi memakai **v5** ``hashes:search`` yang berbasis awalan
hash: klien mengirim awalan 4 byte, server mengembalikan hash penuh, dan
pencocokan akhir dilakukan lokal. Efeknya, domain yang kita tanyakan tidak
pernah terkirim utuh ke Google — sifat privasi yang juga menguntungkan
penelitian ini. Kunci API dibaca dari ``GSB_API_KEY``, tidak pernah ditulis
di kode.

Semua lalu lintas melalui ``src.ethics.create_client``.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

import httpx

from src.config import get_settings

logger = logging.getLogger("blacklist")

GSB_ENDPOINT = "https://safebrowsing.googleapis.com/v5/hashes:search"
GSB_PREFIX_BYTES = 4
# Spec mengizinkan 1000 awalan per permintaan, tetapi awalan dikirim lewat
# query string: 1000 x ~26 karakter (hashPrefixes= + base64 ter-URL-encode)
# menghasilkan URI ~26 KB yang ditolak banyak perantara. 250 aman.
GSB_MAX_PREFIXES = 250


@dataclass
class SourceResult:
    source: str
    hits: dict[str, datetime | None]  # domain -> waktu terdaftar (bila diketahui)
    entries_seen: int = 0
    error: str | None = None


def _domain_of(url: str) -> str | None:
    url = url.strip()
    if not url or url.startswith("#"):
        return None
    if "://" not in url:
        url = "http://" + url
    try:
        host = httpx.URL(url).host
    except Exception:
        return None
    if not host:
        return None
    return host.lower().rstrip(".")


def _parse_time(value: str) -> datetime | None:
    value = (value or "").strip()
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            dt = datetime.strptime(value, fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


async def fetch_openphish(client: httpx.AsyncClient, candidates: set[str]) -> SourceResult:
    """Umpan teks bebas; satu URL per baris, tanpa penanda waktu."""
    settings = get_settings()
    try:
        resp = await client.get(settings.openphish_url)
        resp.raise_for_status()
    except Exception as exc:
        return SourceResult("openphish", {}, error=f"{type(exc).__name__}: {exc}")

    hits: dict[str, datetime | None] = {}
    n = 0
    for line in resp.text.splitlines():
        d = _domain_of(line)
        if d is None:
            continue
        n += 1
        if d in candidates:
            hits[d] = None  # umpan tidak menyertakan waktu
    return SourceResult("openphish", hits, entries_seen=n)


async def fetch_phishtank(client: httpx.AsyncClient, candidates: set[str]) -> SourceResult:
    """CSV dengan kolom ``url`` dan ``submission_time``.

    PhishTank menutup unduhan anonim, sehingga dibutuhkan *app key* gratis
    hasil pendaftaran. Ini satu-satunya sumber yang memberi tahu **kapan**
    sebuah URL dilaporkan, jadi hanya dari sumber ini keunggulan waktu dapat
    dihitung eksak — sumber lain hanya memberi batas atas.
    """
    settings = get_settings()
    if settings.phishtank_url:
        url = settings.phishtank_url
    elif settings.phishtank_app_key:
        url = (
            f"http://data.phishtank.com/data/{settings.phishtank_app_key}"
            "/online-valid.csv"
        )
    else:
        return SourceResult(
            "phishtank",
            {},
            error="PHISHTANK_APP_KEY kosong — sumber dilewati (daftar gratis di phishtank.org)",
        )
    try:
        resp = await client.get(url)
        resp.raise_for_status()
    except Exception as exc:
        return SourceResult("phishtank", {}, error=f"{type(exc).__name__}: {exc}")

    hits: dict[str, datetime | None] = {}
    n = 0
    try:
        reader = csv.DictReader(io.StringIO(resp.text))
        for row in reader:
            d = _domain_of(row.get("url", ""))
            if d is None:
                continue
            n += 1
            if d in candidates:
                hits[d] = _parse_time(row.get("submission_time", ""))
    except csv.Error as exc:
        return SourceResult("phishtank", hits, entries_seen=n, error=str(exc))
    return SourceResult("phishtank", hits, entries_seen=n)


async def fetch_urlhaus(client: httpx.AsyncClient, candidates: set[str]) -> SourceResult:
    """Umpan teks URLhaus. Memerlukan ``URLHAUS_AUTH_KEY`` sejak 2025."""
    settings = get_settings()
    headers = {}
    if settings.urlhaus_auth_key:
        headers["Auth-Key"] = settings.urlhaus_auth_key
    try:
        resp = await client.get(settings.urlhaus_url, headers=headers)
        resp.raise_for_status()
    except Exception as exc:
        return SourceResult("urlhaus", {}, error=f"{type(exc).__name__}: {exc}")

    hits: dict[str, datetime | None] = {}
    n = 0
    for line in resp.text.splitlines():
        d = _domain_of(line)
        if d is None:
            continue
        n += 1
        if d in candidates:
            hits[d] = None
    return SourceResult("urlhaus", hits, entries_seen=n)


# --------------------------- Google Safe Browsing v5 ---------------------------


def gsb_host_suffixes(domain: str) -> list[str]:
    """Sufiks host menurut kanonikalisasi Safe Browsing (maksimal 5)."""
    d = domain.lower().rstrip(".")
    parts = d.split(".")
    out = [d]
    if len(parts) > 2:
        # Mulai dari lima komponen terakhir, buang satu per satu dari depan,
        # berhenti sebelum menyisakan TLD saja.
        start = max(0, len(parts) - 5)
        for i in range(start, len(parts) - 1):
            suffix = ".".join(parts[i:])
            if suffix != d and suffix not in out:
                out.append(suffix)
    return out[:5]


def gsb_expressions(domain: str) -> list[str]:
    """Ekspresi URL yang dihitung hash-nya: ``host/``."""
    return [f"{h}/" for h in gsb_host_suffixes(domain)]


def gsb_full_hash(expression: str) -> bytes:
    return hashlib.sha256(expression.encode("utf-8")).digest()


async def lookup_gsb(client: httpx.AsyncClient, candidates: Iterable[str]) -> SourceResult:
    settings = get_settings()
    if not settings.gsb_api_key:
        return SourceResult(
            "gsb", {}, error="GSB_API_KEY kosong — sumber dilewati (isi di .env)"
        )

    # Peta awalan -> (hash penuh -> HIMPUNAN domain).
    # Himpunan, bukan satu domain: beberapa kandidat menghasilkan ekspresi
    # yang identik karena gsb_host_suffixes menurunkan sufiks induk — apex,
    # www, dan subdomain lain kerap muncul bersama pada satu sertifikat.
    # Memakai satu nilai membuat entri terakhir menimpa yang lain, sehingga
    # domain yang benar-benar terdaftar bisa tidak pernah dapat hit dan
    # hit-nya justru tercatat pada domain saudara yang tidak terdaftar.
    by_prefix: dict[str, dict[bytes, set[str]]] = {}
    for domain in candidates:
        for expr in gsb_expressions(domain):
            full = gsb_full_hash(expr)
            prefix = base64.b64encode(full[:GSB_PREFIX_BYTES]).decode()
            by_prefix.setdefault(prefix, {}).setdefault(full, set()).add(domain)

    prefixes = sorted(by_prefix)
    hits: dict[str, datetime | None] = {}
    error: str | None = None

    for i in range(0, len(prefixes), GSB_MAX_PREFIXES):
        batch = prefixes[i : i + GSB_MAX_PREFIXES]
        params = [("key", settings.gsb_api_key)] + [("hashPrefixes", p) for p in batch]
        try:
            resp = await client.get(GSB_ENDPOINT, params=params)
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            break

        for item in data.get("fullHashes", []):
            try:
                full = base64.b64decode(item["fullHash"])
            except Exception:
                continue
            prefix = base64.b64encode(full[:GSB_PREFIX_BYTES]).decode()
            cocok = by_prefix.get(prefix, {}).get(full)
            if not cocok:
                continue  # awalan cocok tapi hash penuh milik URL lain
            for domain in cocok:
                # None, BUKAN waktu poll: v5 tidak memberi tahu kapan sebuah
                # URL mulai terdaftar. Mengisinya dengan waktu poll akan
                # membuat keunggulan waktu ditandai 'eksak' di ekspor padahal
                # sebenarnya hanya batas atas.
                hits[domain] = None

    return SourceResult("gsb", hits, entries_seen=len(prefixes), error=error)
