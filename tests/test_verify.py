"""Uji verifikasi pasif dan penjaga etikanya."""

import httpx
import pytest

from src.ethics import create_client
from src.verify.passive import (
    _is_private,
    _looks_private_literal,
    fetch_http,
    is_local_name,
)


async def _resolver(host: str) -> list[str]:
    return ["93.184.216.34"]


def _client(handler):
    return create_client(
        transport=httpx.MockTransport(handler), resolver=_resolver, rps=1000, burst=1000
    )


def test_nama_lokal_dikenali():
    assert is_local_name("localhost")
    assert is_local_name("printer.local")
    assert is_local_name("db.internal")
    assert not is_local_name("bri-palsu.top")


def test_literal_privat_dikenali():
    for ip in ("127.0.0.1", "10.0.0.1", "192.168.1.1", "::1", "169.254.1.1"):
        assert _looks_private_literal(ip), ip


def test_literal_publik_lolos():
    assert not _looks_private_literal("93.184.216.34")
    assert not _looks_private_literal("2606:2800:220:1:248:1893:25c8:1946")


def test_nama_host_biasa_bukan_literal_privat():
    # Regresi: memperlakukan "bukan IP" sebagai privat akan memblokir
    # SELURUH navigasi peramban (bug yang pernah terjadi).
    for host in ("ceria123login.pages.dev", "bri.co.id", "contoh.example"):
        assert not _looks_private_literal(host), host


def test_is_private_untuk_alamat_bukan_ip_tetap_konservatif():
    # Dipakai pada daftar hasil DNS yang isinya selalu alamat IP.
    assert _is_private("bukan-ip")


async def test_fetch_http_ambil_judul():
    def handler(request):
        return httpx.Response(200, text="<html><head><title> Masuk  BRI </title></head>")

    async with _client(handler) as c:
        status, url, title, err = await fetch_http(c, "bri-palsu.top")
    assert status == 200 and title == "Masuk BRI" and err is None


async def test_fetch_http_jatuh_ke_http_bila_https_gagal():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.scheme == "https":
            raise httpx.ConnectError("tidak ada TLS")
        return httpx.Response(200, text="<title>polos</title>")

    async with _client(handler) as c:
        status, url, title, err = await fetch_http(c, "contoh.example")
    assert status == 200 and url.startswith("http://")


async def test_fetch_http_melaporkan_kegagalan_tanpa_melempar():
    def handler(request):
        raise httpx.ConnectTimeout("waktu habis")

    async with _client(handler) as c:
        status, url, title, err = await fetch_http(c, "mati.example")
    assert status is None and err is not None
