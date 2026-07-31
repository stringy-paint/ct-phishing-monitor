"""Deteksi label domain yang dibangkitkan mesin (bukan nama merek).

Masalah nyata dari arus CT: token merek pendek muncul secara kebetulan di
dalam pengenal acak, dan penjaga batas non-huruf tidak menolong karena
karakter di sekitarnya berupa angka:

    test-52d83bca.syd.prod.canaries.quickbeam.acm.aws.dev      -> "bca"
    device-local-a19db125-d5e7-473a-b258-6c5332bca05a...        -> "bca"
    r1781130840z76ca6bca.dc2.monitor.radiantlock.org            -> "bca"
    proxy-c3ag2ugm2zck.eu-west-1.rds.amazonaws.com              -> "ugm"

Tiga aturan, diterapkan pada *label pembungkus* (rentang [a-z0-9] antara
pemisah ``.``, ``-``, ``_``):

1. **UUID** — domain memuat pola 8-4-4-4-12 heksadesimal.
2. **Heksadesimal panjang** — label seluruhnya [0-9a-f] dan >= 8 karakter,
   sementara tokennya hanya sebagian dari label itu.
3. **Selang-seling angka/huruf** — label >= 8 karakter dengan >= 3 pergantian
   antara gugus angka dan gugus huruf. Nama yang ditulis manusia hampir tidak
   pernah berganti kelas sesering itu.

Yang sengaja TETAP lolos (bukan label acak):

    bca88.top        1 pergantian, label pendek
    dana88.top       idem
    brimo2024.xyz    1 pergantian
    bca2024login.com 2 pergantian
"""

from __future__ import annotations

import re

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE
)
_HEX_ONLY_RE = re.compile(r"[0-9a-f]+\Z")
_SEPARATORS = ".-_"

_MIN_HEX_LABEL = 8
_MIN_MIXED_LABEL = 8
_MAX_CLASS_SWITCHES = 2  # lebih dari ini dianggap acak


def enclosing_label(haystack: str, pos: int) -> tuple[int, int]:
    """Batas [awal, akhir) label alfanumerik yang memuat posisi ``pos``."""
    start = pos
    while start > 0 and haystack[start - 1] not in _SEPARATORS:
        start -= 1
    end = pos
    n = len(haystack)
    while end < n and haystack[end] not in _SEPARATORS:
        end += 1
    return start, end


def _class_switches(label: str) -> int:
    switches = 0
    prev: str | None = None
    for ch in label:
        cls = "d" if ch.isdigit() else "a" if ch.isalpha() else None
        if cls is None:
            continue
        if prev is not None and cls != prev:
            switches += 1
        prev = cls
    return switches


def looks_machine_generated(haystack: str, token_start: int, token_end: int) -> bool:
    """True bila token pada [token_start, token_end) sebenarnya bagian dari
    pengenal acak, bukan sebutan merek."""
    # Aturan UUID hanya berlaku bila TOKEN-nya berada di dalam UUID itu.
    # Memeriksa seluruh hostname akan membuang pola hosting phishing yang
    # sangat lazim: "<merek>-<kata tempelan>.<uuid kontainer>.<penyedia>"
    # (Azure Blob, Cloudflare Workers/Pages, bucket objek), padahal label
    # mereknya jelas ditulis manusia.
    for m in _UUID_RE.finditer(haystack):
        if m.start() <= token_start and token_end <= m.end():
            return True

    start, end = enclosing_label(haystack, token_start)
    label = haystack[start:end]
    if len(label) <= token_end - token_start:
        return False  # token IS the whole label — jelas disengaja

    if len(label) >= _MIN_HEX_LABEL and _HEX_ONLY_RE.match(label):
        return True

    if len(label) >= _MIN_MIXED_LABEL and _class_switches(label) > _MAX_CLASS_SWITCHES:
        return True

    return False
