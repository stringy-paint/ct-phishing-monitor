"""Verifikasi pasif: DNS, HTTP GET, dan tangkapan layar.

Batas etika bagian 11 ditegakkan di sini, bukan sekadar dijanjikan:

* **DNS** — hanya kueri A/AAAA. Alamat privat/lokal dicatat lalu domainnya
  TIDAK diambil lewat HTTP maupun peramban.
* **HTTP** — melalui ``src.ethics.create_client`` (GET tanpa badan, blokir
  jaringan privat, batas laju adaptif).
* **Peramban** — Playwright dijalankan dengan konteks bersih sekali pakai dan
  pencegat rute yang **membatalkan** setiap permintaan bukan-GET dan setiap
  permintaan ke tujuan lokal/privat. Formulir tidak diisi, tombol tidak
  diklik, unduhan ditolak: satu kali muat halaman lalu tangkap layar.

Tidak ada pemindaian porta, tidak ada uji kerentanan, tidak ada interaksi.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import dns.asyncresolver
import dns.exception
import httpx

from src.config import get_settings
from src.ethics import DestinationUnverified, EthicsViolation, RateLimited, create_client

logger = logging.getLogger("verify")

# Nama yang tidak boleh disentuh peramban meski DNS-nya publik.
_LOCAL_SUFFIXES = (".local", ".internal", ".localdomain", ".home.arpa")
_LOCAL_NAMES = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


@dataclass
class VerifyResult:
    domain: str
    dns_resolves: bool | None = None
    ip_addresses: list[str] = field(default_factory=list)
    http_status: int | None = None
    final_url: str | None = None
    page_title: str | None = None
    screenshot_path: str | None = None
    error: str | None = None
    duration_ms: int = 0

    @property
    def points_to_private(self) -> bool:
        return any(_is_private(ip) for ip in self.ip_addresses)


def _is_private(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return True
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not ip.is_global


def is_local_name(host: str) -> bool:
    h = host.lower().rstrip(".")
    return h in _LOCAL_NAMES or h.endswith(_LOCAL_SUFFIXES)


async def resolve(domain: str, timeout: float = 10.0) -> tuple[bool | None, list[str]]:
    """Resolusi A/AAAA. (resolves, addresses). None = kesalahan resolver."""
    resolver = dns.asyncresolver.Resolver()
    resolver.lifetime = timeout
    resolver.timeout = timeout
    addrs: list[str] = []
    nxdomain = False
    for rtype in ("A", "AAAA"):
        try:
            answer = await resolver.resolve(domain, rtype)
            addrs.extend(str(r) for r in answer)
        except dns.resolver.NXDOMAIN:
            nxdomain = True
        except (dns.resolver.NoAnswer, dns.resolver.NoNameservers):
            continue
        except (dns.exception.Timeout, dns.exception.DNSException):
            continue
    if addrs:
        return True, sorted(set(addrs))
    return (False if nxdomain else None), []


async def fetch_http(client: httpx.AsyncClient, domain: str) -> tuple[int | None, str | None, str | None, str | None]:
    """GET https lalu http. (status, final_url, title, error)."""
    last_error: str | None = None
    for scheme in ("https", "http"):
        url = f"{scheme}://{domain}/"
        try:
            resp = await client.get(url)
        except (EthicsViolation, DestinationUnverified, RateLimited) as exc:
            return None, None, None, f"{type(exc).__name__}: {exc}"
        except httpx.HTTPError as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            continue
        title = None
        try:
            m = _TITLE_RE.search(resp.text[:200_000])
            if m:
                title = re.sub(r"\s+", " ", m.group(1)).strip()[:300]
        except Exception:
            pass
        return resp.status_code, str(resp.url), title, None
    return None, None, None, last_error


class Screenshotter:
    """Pembungkus Playwright dengan penjaga etika.

    Peramban dijalankan satu kali; tiap domain memakai konteks baru sehingga
    tidak ada kuki/penyimpanan yang bocor antar-situs (lingkungan terisolasi).
    """

    def __init__(
        self,
        out_dir: Path,
        timeout_s: float,
        width: int,
        height: int,
        stamp: str | None = None,
    ) -> None:
        self._out_dir = out_dir
        # Penanda waktu pada nama berkas: tanpa ini, pemeriksaan ulang
        # menimpa tangkapan layar lama, padahal justru perubahan tampilan
        # antar-waktu itu yang menjadi bukti (situs phishing cepat berubah
        # atau dicabut).
        self._stamp = stamp or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        self._timeout_ms = int(timeout_s * 1000)
        self._width = width
        self._height = height
        self._pw = None
        self._browser = None

    async def __aenter__(self) -> "Screenshotter":
        from playwright.async_api import async_playwright

        self._out_dir.mkdir(parents=True, exist_ok=True)
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(
            headless=True,
            args=[
                "--disable-background-networking",
                "--disable-sync",
                "--no-default-browser-check",
                "--no-first-run",
                "--disable-extensions",
            ],
        )
        return self

    async def __aexit__(self, *exc) -> None:
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()

    async def capture(self, domain: str, url: str) -> tuple[str | None, str | None]:
        """(path, error). Mengembalikan path relatif terhadap akar proyek."""
        assert self._browser is not None
        safe = re.sub(r"[^a-z0-9.-]", "_", domain.lower())[:100]
        path = self._out_dir / f"{safe}__{self._stamp}.png"

        context = await self._browser.new_context(
            viewport={"width": self._width, "height": self._height},
            java_script_enabled=True,
            ignore_https_errors=True,  # sertifikat penyaru sering tidak sah
            accept_downloads=False,
            user_agent=get_settings().user_agent,
            # Permintaan dari Service Worker TIDAK melewati context.route,
            # sehingga POST dari service worker bisa lolos penjaga. Diblokir
            # sepenuhnya — halaman statis tidak membutuhkannya.
            service_workers="block",
        )
        blocked: list[str] = []

        async def guard(route, request):
            # Penjaga etika bagian 11 di lapisan peramban.
            if request.method.upper() != "GET":
                blocked.append(f"{request.method} {request.url}")
                await route.abort()
                return
            try:
                host = httpx.URL(request.url).host or ""
            except Exception:
                await route.abort()
                return
            if not host or is_local_name(host) or _looks_private_literal(host):
                blocked.append(request.url)
                await route.abort()
                return
            await route.continue_()

        await context.route("**/*", guard)
        page = await context.new_page()
        page.set_default_timeout(self._timeout_ms)
        error: str | None = None
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=self._timeout_ms)
            # Beri jeda singkat agar render selesai; tanpa interaksi apa pun.
            await page.wait_for_timeout(1500)
            await page.screenshot(path=str(path), full_page=False)
        except Exception as exc:
            error = f"{type(exc).__name__}: {str(exc)[:200]}"
            path = None  # type: ignore[assignment]
        finally:
            await context.close()

        if blocked:
            logger.debug("[%s] %d permintaan diblokir penjaga", domain, len(blocked))
        return (str(path) if path else None), error


def _looks_private_literal(host: str) -> bool:
    """True hanya bila host BERUPA alamat IP literal di rentang privat.

    Nama host biasa mengembalikan False di sini — pemeriksaan DNS-nya sudah
    dilakukan ``verify_domain`` sebelum peramban dijalankan, dan meresolusi
    setiap sub-permintaan halaman akan terlalu lambat. Membalik logika ini
    (menganggap "bukan IP" sebagai privat) akan memblokir seluruh navigasi.
    """
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not ip.is_global


async def verify_domain(
    domain: str,
    client: httpx.AsyncClient,
    shooter: Screenshotter | None,
) -> VerifyResult:
    t0 = time.perf_counter()
    result = VerifyResult(domain=domain)

    if is_local_name(domain):
        result.error = "nama lokal — dilewati (batas etika §11)"
        result.duration_ms = int((time.perf_counter() - t0) * 1000)
        return result

    resolves, addrs = await resolve(domain)
    result.dns_resolves = resolves
    result.ip_addresses = addrs

    if not resolves:
        result.duration_ms = int((time.perf_counter() - t0) * 1000)
        return result

    if result.points_to_private:
        result.error = "mengarah ke jaringan privat — tidak diambil (§11)"
        result.duration_ms = int((time.perf_counter() - t0) * 1000)
        return result

    status, final_url, title, err = await fetch_http(client, domain)
    result.http_status = status
    result.final_url = final_url
    result.page_title = title
    result.error = err

    if shooter is not None and status is not None and 200 <= status < 400:
        shot, shot_err = await shooter.capture(domain, final_url or f"https://{domain}/")
        result.screenshot_path = shot
        if shot_err and not result.error:
            result.error = f"tangkapan layar: {shot_err}"

    result.duration_ms = int((time.perf_counter() - t0) * 1000)
    return result
