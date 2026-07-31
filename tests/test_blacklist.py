"""Uji sumber daftar hitam, termasuk kanonikalisasi Safe Browsing v5."""

import base64
import hashlib

import httpx
import pytest

from src.blacklist.sources import (
    fetch_openphish,
    gsb_expressions,
    gsb_full_hash,
    gsb_host_suffixes,
    lookup_gsb,
)
from src.ethics import create_client


async def _resolver(host: str) -> list[str]:
    return ["93.184.216.34"]


def _client(handler):
    return create_client(
        transport=httpx.MockTransport(handler), resolver=_resolver, rps=1000, burst=1000
    )


def test_host_suffixes_domain_sederhana():
    assert gsb_host_suffixes("contoh.com") == ["contoh.com"]


def test_host_suffixes_bersubdomain():
    hasil = gsb_host_suffixes("a.b.c.contoh.com")
    assert hasil[0] == "a.b.c.contoh.com"
    assert "contoh.com" in hasil
    assert len(hasil) <= 5


def test_host_suffixes_maksimal_lima():
    assert len(gsb_host_suffixes("a.b.c.d.e.f.g.contoh.com")) <= 5


def test_expressions_berakhiran_garis_miring():
    assert all(e.endswith("/") for e in gsb_expressions("bri-login.top"))


def test_full_hash_sesuai_sha256():
    assert gsb_full_hash("contoh.com/") == hashlib.sha256(b"contoh.com/").digest()


async def test_openphish_mencocokkan_kandidat():
    umpan = "http://jahat.example/login\nhttps://bri-palsu.top/masuk\n# komentar\n"

    def handler(request):
        return httpx.Response(200, text=umpan)

    async with _client(handler) as c:
        r = await fetch_openphish(c, {"bri-palsu.top"})
    assert r.error is None
    assert set(r.hits) == {"bri-palsu.top"}
    assert r.entries_seen == 2


async def test_openphish_gagal_tidak_melempar():
    def handler(request):
        return httpx.Response(503, text="")

    async with _client(handler) as c:
        r = await fetch_openphish(c, {"apa.pun"})
    assert r.error is not None and r.hits == {}


async def test_gsb_mencocokkan_hash_penuh(monkeypatch):
    from src.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("GSB_API_KEY", "kunci-uji")
    get_settings.cache_clear()

    target = "bri-palsu.top"
    full = gsb_full_hash(f"{target}/")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("key") == "kunci-uji"
        return httpx.Response(
            200,
            json={
                "fullHashes": [
                    {
                        "fullHash": base64.b64encode(full).decode(),
                        "fullHashDetails": [{"threatType": "SOCIAL_ENGINEERING"}],
                    }
                ],
                "cacheDuration": "300s",
            },
        )

    async with _client(handler) as c:
        r = await lookup_gsb(c, [target, "aman.co.id"])

    assert r.error is None
    assert set(r.hits) == {target}
    get_settings.cache_clear()


async def test_gsb_tanpa_kunci_dilewati(monkeypatch):
    from src.config import get_settings

    get_settings.cache_clear()
    monkeypatch.setenv("GSB_API_KEY", "")
    get_settings.cache_clear()

    def handler(request):
        raise AssertionError("tidak boleh ada permintaan tanpa kunci API")

    async with _client(handler) as c:
        r = await lookup_gsb(c, ["apa.pun"])
    assert r.hits == {} and "GSB_API_KEY" in (r.error or "")
    get_settings.cache_clear()
