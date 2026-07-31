"""Uji penjaga etika — batasan bagian 11 harus ditegakkan, bukan dicatat."""

import socket

import httpx
import pytest

from src.ethics import DestinationUnverified, EthicsViolation, create_client


def _ok_handler(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text="ok")


async def _public_resolver(host: str) -> list[str]:
    return ["93.184.216.34"]


async def _private_resolver(host: str) -> list[str]:
    return ["192.168.1.5"]


def _client(handler=_ok_handler, resolver=_public_resolver) -> httpx.AsyncClient:
    return create_client(
        transport=httpx.MockTransport(handler), resolver=resolver, rps=1000, burst=1000
    )


async def test_metode_selain_get_ditolak():
    async with _client() as c:
        for method in ("POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"):
            with pytest.raises(EthicsViolation):
                await c.request(method, "https://contoh-target.com/login")


async def test_get_publik_lolos():
    async with _client() as c:
        resp = await c.get("https://contoh-target.com/")
        assert resp.status_code == 200


async def test_alamat_loopback_literal_ditolak():
    async with _client() as c:
        with pytest.raises(EthicsViolation):
            await c.get("http://127.0.0.1/admin")


async def test_alamat_privat_literal_ditolak():
    async with _client() as c:
        for target in ("http://10.0.0.1/", "http://192.168.1.1/", "http://[::1]/"):
            with pytest.raises(EthicsViolation):
                await c.get(target)


async def test_host_yang_mengarah_ke_jaringan_privat_ditolak():
    async with _client(resolver=_private_resolver) as c:
        with pytest.raises(EthicsViolation):
            await c.get("https://rebinding.contoh.com/")


async def test_redirect_ke_jaringan_privat_juga_ditolak():
    def redirect_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "publik.contoh.com":
            return httpx.Response(302, headers={"location": "http://127.0.0.1/rahasia"})
        return httpx.Response(200)

    async with _client(handler=redirect_handler) as c:
        with pytest.raises(EthicsViolation):
            await c.get("https://publik.contoh.com/")


async def test_get_dengan_badan_ditolak():
    # GET + data adalah pengiriman formulir dalam segala hal kecuali namanya.
    async with _client() as c:
        with pytest.raises(EthicsViolation):
            await c.request(
                "GET", "https://contoh-target.com/login", data={"user": "a", "pass": "b"}
            )
        with pytest.raises(EthicsViolation):
            await c.request("GET", "https://contoh-target.com/", content=b"rahasia")


async def test_resolusi_gagal_berarti_ditolak_fail_closed():
    async def failing_resolver(host: str) -> list[str]:
        raise socket.gaierror("SERVFAIL")

    async with _client(resolver=failing_resolver) as c:
        with pytest.raises(DestinationUnverified):
            await c.get("https://tidak-terbukti-publik.contoh.com/")


async def test_resolusi_kosong_juga_ditolak():
    async def empty_resolver(host: str) -> list[str]:
        return []

    async with _client(resolver=empty_resolver) as c:
        with pytest.raises(DestinationUnverified):
            await c.get("https://tanpa-alamat.contoh.com/")
