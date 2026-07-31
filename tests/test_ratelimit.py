"""Uji pengendalian laju adaptif (Blok 0 — batas etika bagian 11).

Log CT publik dijalankan sukarela oleh operator. Sistem wajib mundur ketika
ditolak, bukan terus menghantam — termasuk saat mengejar ketertinggalan.
"""

import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from src.ethics import (
    EthicsTransport,
    RateLimited,
    _parse_retry_after,
    create_client,
)


async def _resolver(host: str) -> list[str]:
    return ["93.184.216.34"]


def _client(handler, **kw):
    kw.setdefault("rps", 1000)
    kw.setdefault("burst", 1000)
    return create_client(
        transport=httpx.MockTransport(handler), resolver=_resolver, **kw
    )


# ---------------------------- Retry-After parsing ----------------------------


def test_retry_after_detik():
    assert _parse_retry_after("120") == 120.0


def test_retry_after_tanggal_http():
    besok = datetime.now(timezone.utc) + timedelta(seconds=90)
    header = besok.strftime("%a, %d %b %Y %H:%M:%S GMT")
    nilai = _parse_retry_after(header)
    assert nilai is not None and 60 <= nilai <= 120


def test_retry_after_tanggal_lampau_jadi_nol():
    lampau = datetime.now(timezone.utc) - timedelta(hours=1)
    header = lampau.strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert _parse_retry_after(header) == 0.0


def test_retry_after_kosong_atau_ngawur():
    assert _parse_retry_after(None) is None
    assert _parse_retry_after("") is None
    assert _parse_retry_after("segera") is None


# ------------------------------ perilaku adaptif ------------------------------


async def test_429_menurunkan_laju_host():
    def handler(request):
        return httpx.Response(429, headers={"retry-after": "1"})

    async with _client(handler) as c:
        transport = c._transport
        await c.get("https://sibuk.example/a")
        bucket = transport._buckets["sibuk.example"]
        assert bucket.throttle_level == 1
        assert bucket.rate < 1000
        assert bucket.cooldown_until > time.monotonic()


async def test_429_berulang_menurunkan_bertingkat_tapi_ada_lantai():
    def handler(request):
        return httpx.Response(429, headers={"retry-after": "0"})

    async with _client(handler) as c:
        transport = c._transport
        for _ in range(12):
            await c.get("https://sibuk.example/a")
        bucket = transport._buckets["sibuk.example"]
        assert bucket.throttle_level == 12
        # Laju tidak boleh jatuh ke nol (pipa akan macet selamanya).
        assert bucket.rate >= 0.2


async def test_503_juga_dianggap_penolakan_laju():
    def handler(request):
        return httpx.Response(503, headers={"retry-after": "0"})

    async with _client(handler) as c:
        await c.get("https://lemah.example/")
        assert c._transport._buckets["lemah.example"].throttle_level == 1


async def test_masa_tunggu_panjang_melempar_rate_limited():
    """Menahan koneksi berjam-jam akan memblokir log lain — pemanggil harus
    diberi tahu agar bisa mundur sendiri."""

    def handler(request):
        return httpx.Response(429, headers={"retry-after": "3600"})

    async with _client(handler, max_sleep_s=5) as c:
        await c.get("https://sibuk.example/")  # menyetel cooldown
        with pytest.raises(RateLimited) as exc:
            await c.get("https://sibuk.example/")
        assert exc.value.host == "sibuk.example"
        assert exc.value.retry_after_s > 60


async def test_retry_after_server_dibatasi():
    """Retry-After berjam-jam tidak boleh mengunci host sampai restart."""
    from src.ethics import _MAX_COOLDOWN_S

    def handler(request):
        return httpx.Response(429, headers={"retry-after": "86400"})  # sehari

    async with _client(handler, max_sleep_s=0) as c:
        await c.get("https://sibuk.example/")
        bucket = c._transport._buckets["sibuk.example"]
        sisa = bucket.cooldown_until - time.monotonic()
        assert sisa <= _MAX_COOLDOWN_S + 1
        assert sisa > 60  # tetap mundur cukup lama


async def test_cooldown_hanya_berlaku_untuk_host_bersangkutan():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "sibuk.example":
            return httpx.Response(429, headers={"retry-after": "3600"})
        return httpx.Response(200)

    async with _client(handler, max_sleep_s=1) as c:
        await c.get("https://sibuk.example/")
        with pytest.raises(RateLimited):
            await c.get("https://sibuk.example/")
        # Host lain tidak boleh ikut terkena.
        assert (await c.get("https://sehat.example/")).status_code == 200


async def test_pemulihan_setelah_rentetan_berhasil():
    keadaan = {"tolak": True}

    def handler(request):
        if keadaan["tolak"]:
            return httpx.Response(429, headers={"retry-after": "0"})
        return httpx.Response(200)

    async with _client(handler) as c:
        transport = c._transport
        await c.get("https://pulih.example/")
        bucket = transport._buckets["pulih.example"]
        assert bucket.throttle_level == 1
        laju_tertekan = bucket.rate

        keadaan["tolak"] = False
        for _ in range(50):
            await c.get("https://pulih.example/")
        assert bucket.throttle_level == 0
        assert bucket.rate > laju_tertekan


async def test_tanpa_retry_after_memakai_mundur_eksponensial():
    def handler(request):
        return httpx.Response(429)  # tanpa header

    async with _client(handler, max_sleep_s=0) as c:
        transport = c._transport
        await c.get("https://tanpaheader.example/")
        bucket = transport._buckets["tanpaheader.example"]
        assert bucket.cooldown_until - time.monotonic() > 10


async def test_balasan_sukses_tidak_mengubah_laju():
    def handler(request):
        return httpx.Response(200)

    async with _client(handler) as c:
        for _ in range(5):
            await c.get("https://normal.example/")
        assert c._transport._buckets["normal.example"].throttle_level == 0
