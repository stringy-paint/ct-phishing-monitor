"""Penegakan batas etika (spesifikasi bagian 11) di lapisan kode.

Seluruh lalu lintas HTTP proyek WAJIB melalui klien dari ``create_client()``.
Penjaga di sini menolak permintaan yang melanggar batas pengamatan pasif:

1. Hanya metode GET yang diizinkan, DAN permintaan tidak boleh membawa badan
   (body). Verb saja tidak cukup: ``GET`` dengan ``data={...}`` adalah
   pengiriman formulir dalam segala hal kecuali namanya, dan banyak server
   memprosesnya. Keduanya memunculkan ``EthicsViolation``.
2. Tujuan ke jaringan lokal/privat ditolak (loopback, RFC 1918, link-local,
   CGNAT, multicast, reserved). Pemeriksaan berlaku untuk alamat literal
   maupun hasil resolusi DNS, dan diulang pada setiap lompatan redirect.
3. Bila penjaga TIDAK DAPAT membuktikan tujuan bersifat publik (resolusi DNS
   gagal), permintaan ditolak — *fail closed*, bukan diteruskan. Penolakan
   jenis ini memakai ``DestinationUnverified`` yang bersifat sementara
   (pemanggil boleh mencoba lagi nanti), berbeda dari ``EthicsViolation``
   yang menandakan pelanggaran kebijakan dan sengaja fatal.
4. Laju permintaan dibatasi per host (token bucket) dan **beradaptasi**: bila
   sebuah host membalas 429/503, penjaga menghormati ``Retry-After``, menahan
   permintaan berikutnya sampai masa tunggu habis, dan menurunkan laju dasar
   host tersebut. Laju pulih perlahan setelah rentetan permintaan berhasil.
   Ini menegakkan "batasi laju permintaan" (§11) untuk SEMUA jalur HTTP,
   termasuk pengejaran ketertinggalan yang menumpuk setelah proses berhenti.

Nama host yang diperiksa diambil dari ``request.url.raw_host`` (bentuk
punycode) — nama yang sama yang dipakai httpx saat membuka koneksi. Memakai
``.host`` (bentuk unicode) berbahaya: codec IDNA milik ``getaddrinfo`` dapat
memetakan nama ke domain yang berbeda dari yang benar-benar dihubungi.

Catatan untuk tahap berikutnya: verifikator pasif (Tahap 3) harus memakai
klien ini untuk HTTP, dan penjaga setara wajib dipasang pada Playwright
(route interception) sebelum tangkapan layar diaktifkan.

Keterbatasan yang diterima dan didokumentasikan: penjaga meresolusi nama
secara terpisah dari resolusi milik httpx, sehingga jendela DNS-rebinding
(kedua resolusi berhasil tetapi berbeda) masih ada secara teoretis. Menutup
celah itu sepenuhnya menuntut penjaga menjadi satu-satunya resolver dan
menyuntikkan alamat terverifikasi ke transport. Untuk monitor pasif yang
hanya melakukan GET tanpa badan, risiko sisa ini diterima.
"""

from __future__ import annotations

import asyncio
import email.utils
import ipaddress
import logging
import socket
import time
from collections import OrderedDict
from typing import Awaitable, Callable, Iterable

import httpx

from src.config import get_settings

logger = logging.getLogger(__name__)

ALLOWED_METHODS = frozenset({"GET"})

_DNS_CACHE_TTL_S = 300.0
_DNS_CACHE_MAX = 4096
_BUCKETS_MAX = 4096

# Status yang berarti "kamu terlalu cepat / layanan sedang kewalahan".
_BACKPRESSURE_STATUS = frozenset({429, 503})
# Berapa permintaan berhasil berturut-turut sebelum laju dipulihkan setingkat.
_RECOVERY_STREAK = 50
# Batas atas masa tunggu, termasuk untuk nilai Retry-After dari server.
_MAX_COOLDOWN_S = 1800.0


class EthicsViolation(RuntimeError):
    """Permintaan melanggar batas etika bagian 11 — sengaja fatal."""


class DestinationUnverified(RuntimeError):
    """Tujuan tidak dapat dibuktikan publik; permintaan ditolak (sementara)."""


class RateLimited(RuntimeError):
    """Host sedang menolak; masa tunggu lebih lama dari batas tunggu sinkron.

    Pemanggil harus mundur dan mencoba lagi nanti, bukan mengulang segera.
    """

    def __init__(self, host: str, retry_after_s: float) -> None:
        super().__init__(
            f"{host} membatasi laju; tunggu {retry_after_s:.0f} detik sebelum mencoba lagi"
        )
        self.host = host
        self.retry_after_s = retry_after_s


Resolver = Callable[[str], Awaitable[Iterable[str]]]


async def _default_resolver(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return [info[4][0] for info in infos]


def _address_forbidden(addr: str) -> bool:
    ip = ipaddress.ip_address(addr.split("%", 1)[0])
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not ip.is_global


def _parse_retry_after(value: str | None) -> float | None:
    """``Retry-After`` boleh berupa detik atau tanggal HTTP."""
    if not value:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    import datetime as _dt

    if when.tzinfo is None:
        when = when.replace(tzinfo=_dt.timezone.utc)
    return max(0.0, (when - _dt.datetime.now(_dt.timezone.utc)).total_seconds())


class _TokenBucket:
    def __init__(self, rate: float, burst: int) -> None:
        self._rate = rate
        self._base_rate = rate
        self._capacity = float(burst)
        self._tokens = float(burst)
        self._updated = time.monotonic()
        self._lock = asyncio.Lock()
        # Keadaan adaptif terhadap 429/503.
        self.throttle_level = 0
        self.cooldown_until = 0.0
        self.success_streak = 0

    @property
    def rate(self) -> float:
        return self._rate

    def set_throttle(self, level: int, min_rate: float) -> None:
        self.throttle_level = max(0, level)
        self._rate = max(min_rate, self._base_rate / (2**self.throttle_level))

    async def acquire(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                self._tokens = min(
                    self._capacity, self._tokens + (now - self._updated) * self._rate
                )
                self._updated = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                wait = (1.0 - self._tokens) / self._rate
            await asyncio.sleep(wait)


class EthicsTransport(httpx.AsyncBaseTransport):
    """Pembungkus transport httpx yang menegakkan batas bagian 11."""

    def __init__(
        self,
        inner: httpx.AsyncBaseTransport,
        *,
        rps: float,
        burst: int,
        resolver: Resolver | None = None,
        max_sleep_s: float = 60.0,
        min_rps: float = 0.2,
    ) -> None:
        self._inner = inner
        self._resolver = resolver or _default_resolver
        self._rps = rps
        self._burst = burst
        self._max_sleep_s = max_sleep_s
        self._min_rps = min_rps
        self._buckets: OrderedDict[str, _TokenBucket] = OrderedDict()
        self._dns_cache: OrderedDict[str, tuple[float, bool]] = OrderedDict()
        self._dns_lock = asyncio.Lock()

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        method = request.method.upper()
        if method not in ALLOWED_METHODS:
            raise EthicsViolation(
                f"Metode {method} ke {request.url} ditolak: hanya GET yang "
                "diizinkan (pengamatan pasif, spesifikasi bagian 11)."
            )
        if _has_body(request):
            raise EthicsViolation(
                f"Permintaan ke {request.url} membawa badan (body) — ditolak: "
                "pengiriman formulir/kredensial dilarang (bagian 11)."
            )

        raw_host = request.url.raw_host
        if not raw_host:
            raise EthicsViolation(f"URL tanpa host ditolak: {request.url!r}")
        host = raw_host.decode("ascii", errors="strict")
        await self._assert_public(host)

        bucket = self._buckets.get(host)
        if bucket is None:
            bucket = _TokenBucket(self._rps, self._burst)
            self._buckets[host] = bucket
            while len(self._buckets) > _BUCKETS_MAX:
                self._buckets.popitem(last=False)
        else:
            self._buckets.move_to_end(host)

        await self._await_cooldown(host, bucket)
        await bucket.acquire()

        response = await self._inner.handle_async_request(request)
        self._observe(host, bucket, response)
        return response

    async def _await_cooldown(self, host: str, bucket: _TokenBucket) -> None:
        remaining = bucket.cooldown_until - time.monotonic()
        if remaining <= 0:
            return
        if remaining > self._max_sleep_s:
            # Terlalu lama untuk ditunggu di tempat: beri tahu pemanggil agar
            # mundur, alih-alih menahan koneksi dan task lain.
            raise RateLimited(host, remaining)
        logger.info("Menahan permintaan ke %s selama %.0f detik", host, remaining)
        await asyncio.sleep(remaining)

    def _observe(
        self, host: str, bucket: _TokenBucket, response: httpx.Response
    ) -> None:
        """Sesuaikan laju host berdasarkan balasannya."""
        if response.status_code in _BACKPRESSURE_STATUS:
            bucket.success_streak = 0
            bucket.set_throttle(bucket.throttle_level + 1, self._min_rps)
            retry_after = _parse_retry_after(response.headers.get("retry-after"))
            if retry_after is None:
                # Tanpa petunjuk server: mundur eksponensial dengan batas atas.
                retry_after = min(600.0, 15.0 * (2 ** (bucket.throttle_level - 1)))
            # Batasi juga nilai DARI server: sebagian mengirim Retry-After
            # berjam-jam (atau tanggal jauh), yang akan mengunci host itu
            # sampai proses direstart. Pemantauan CT harus tetap mencoba lagi.
            retry_after = min(retry_after, _MAX_COOLDOWN_S)
            bucket.cooldown_until = time.monotonic() + retry_after
            logger.warning(
                "%s membalas %d; laju diturunkan ke %.2f req/s, tunggu %.0f detik",
                host, response.status_code, bucket.rate, retry_after,
            )
            return

        if response.status_code < 400 and bucket.throttle_level:
            bucket.success_streak += 1
            if bucket.success_streak >= _RECOVERY_STREAK:
                bucket.success_streak = 0
                bucket.set_throttle(bucket.throttle_level - 1, self._min_rps)
                logger.info(
                    "%s stabil kembali; laju dinaikkan ke %.2f req/s", host, bucket.rate
                )

    async def _assert_public(self, host: str) -> None:
        # Alamat literal diperiksa langsung, tanpa DNS.
        try:
            if _address_forbidden(host):
                raise EthicsViolation(
                    f"Tujuan {host!r} berada di jaringan privat/lokal — ditolak "
                    "(spesifikasi bagian 11: tanpa akses jaringan lokal)."
                )
            return
        except ValueError:
            pass  # bukan alamat literal — lanjut ke resolusi DNS

        async with self._dns_lock:
            cached = self._dns_cache.get(host)
            if cached is not None and cached[0] > time.monotonic():
                if cached[1]:
                    raise EthicsViolation(
                        f"Host {host!r} mengarah ke jaringan privat/lokal — ditolak."
                    )
                return

        try:
            addrs = list(await self._resolver(host))
        except (OSError, UnicodeError) as exc:
            # Fail closed: tanpa bukti tujuan publik, permintaan tidak dikirim.
            # Kegagalan tidak di-cache agar host sah pulih sendiri nanti.
            raise DestinationUnverified(
                f"Resolusi {host!r} gagal ({exc}) — permintaan ditolak karena "
                "penjaga tidak dapat membuktikan tujuan berada di jaringan publik."
            ) from exc

        if not addrs:
            raise DestinationUnverified(
                f"Resolusi {host!r} tidak mengembalikan alamat — permintaan ditolak."
            )

        forbidden = any(_address_forbidden(a) for a in addrs)
        async with self._dns_lock:
            now = time.monotonic()
            expired = [h for h, (exp, _) in self._dns_cache.items() if exp <= now]
            for h in expired:
                del self._dns_cache[h]
            self._dns_cache[host] = (now + _DNS_CACHE_TTL_S, forbidden)
            self._dns_cache.move_to_end(host)
            while len(self._dns_cache) > _DNS_CACHE_MAX:
                self._dns_cache.popitem(last=False)

        if forbidden:
            raise EthicsViolation(
                f"Host {host!r} mengarah ke jaringan privat/lokal ({addrs}) — "
                "ditolak (spesifikasi bagian 11)."
            )

    async def aclose(self) -> None:
        await self._inner.aclose()


def _has_body(request: httpx.Request) -> bool:
    if request.headers.get("content-length", "").strip() not in ("", "0"):
        return True
    if "transfer-encoding" in request.headers:
        return True
    stream = getattr(request, "stream", None)
    if isinstance(stream, httpx.SyncByteStream | httpx.AsyncByteStream):
        # Badan yang sudah dimuat terekspos sebagai ``_content``; aliran yang
        # belum dibaca tidak boleh dikonsumsi di sini, dan sudah tertangkap
        # oleh pemeriksaan header di atas.
        return bool(getattr(request, "_content", b""))
    return False


def create_client(
    *,
    timeout: float | None = None,
    headers: dict[str, str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    resolver: Resolver | None = None,
    rps: float | None = None,
    burst: int | None = None,
    max_sleep_s: float | None = None,
    min_rps: float | None = None,
) -> httpx.AsyncClient:
    """Satu-satunya cara membuat klien HTTP di proyek ini.

    ``transport`` dan ``resolver`` dapat disuntik untuk pengujian; penjaga
    etika tetap membungkus keduanya dan tidak dapat dilepas.
    """
    settings = get_settings()
    inner = transport or httpx.AsyncHTTPTransport(retries=2)
    guard = EthicsTransport(
        inner,
        rps=rps if rps is not None else settings.rate_limit_rps,
        burst=burst if burst is not None else settings.rate_limit_burst,
        resolver=resolver,
        max_sleep_s=(
            max_sleep_s if max_sleep_s is not None else settings.rate_limit_max_sleep_s
        ),
        min_rps=min_rps if min_rps is not None else settings.rate_limit_min_rps,
    )
    all_headers = {"User-Agent": settings.user_agent}
    if headers:
        all_headers.update(headers)
    return httpx.AsyncClient(
        transport=guard,
        follow_redirects=True,
        timeout=timeout if timeout is not None else settings.http_timeout_s,
        headers=all_headers,
    )
