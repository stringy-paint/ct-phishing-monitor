"""Pemecahan nama domain menjadi frasa terbaca (spesifikasi bagian 7, langkah 1-2).

Model embedding dilatih pada bahasa manusia, bukan pada nama host. Karena itu
``masuk-brimo2024.online`` harus lebih dulu diubah menjadi ``masuk brimo``
supaya kemiripan semantiknya bermakna.

Tiga tahap:

1. Buang akhiran publik (``.co.id``, ``.com``) dan label infrastruktur yang
   tidak membawa makna merek (``www``, ``api``, ``cdn``, ...).
2. Pecah pada pemisah ``-`` ``_`` ``.`` dan pada batas huruf/angka.
3. Pecah lagi gabungan kata yang menempel memakai kosakata yang diketahui
   (alias target + kata tempelan berisiko), dengan pencocokan terpanjang —
   sehingga ``masukbrimo`` menjadi ``masuk brimo``.
"""

from __future__ import annotations

import re

import tldextract

_extract = tldextract.TLDExtract(suffix_list_urls=())

# Label yang hampir selalu infrastruktur, bukan bagian dari nama merek.
LABEL_INFRA = frozenset(
    {
        "www", "www1", "www2", "api", "cdn", "mail", "smtp", "imap", "pop",
        "ns1", "ns2", "mx", "ftp", "webmail", "webdisk", "cpanel", "autodiscover",
        "cpcalendars", "cpcontacts", "static", "assets", "img", "media",
        "dev", "staging", "test", "app", "web", "server", "host", "cloud",
    }
)

_PISAH = re.compile(r"[-_.]+")
_BATAS_ANGKA = re.compile(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])")


def _pecah_gabungan(token: str, kosakata: list[str]) -> list[str]:
    """Pecah kata menempel memakai pencocokan terpanjang dari kosakata."""
    if len(token) <= 3 or token in kosakata:
        return [token]
    hasil: list[str] = []
    i = 0
    n = len(token)
    while i < n:
        cocok = None
        for kata in kosakata:  # sudah terurut menurun menurut panjang
            if len(kata) >= 3 and token.startswith(kata, i):
                cocok = kata
                break
        if cocok:
            hasil.append(cocok)
            i += len(cocok)
        else:
            # Kumpulkan karakter sampai kosakata berikutnya cocok.
            j = i + 1
            while j < n and not any(
                len(k) >= 3 and token.startswith(k, j) for k in kosakata
            ):
                j += 1
            hasil.append(token[i:j])
            i = j
    return [h for h in hasil if h]


def domain_ke_frasa(domain: str, kosakata: list[str] | None = None) -> str:
    """Ubah nama domain menjadi frasa terbaca untuk embedding."""
    d = domain.strip().lower().rstrip(".")
    if d.startswith("*."):
        d = d[2:]

    ext = _extract(d)
    # Akhiran publik dibuang; sisanya (subdomain + SLD) yang membawa makna.
    inti = ".".join(p for p in (ext.subdomain, ext.domain) if p) or d

    kosakata = kosakata or []
    token: list[str] = []
    for bagian in _PISAH.split(inti):
        if not bagian or bagian in LABEL_INFRA:
            continue
        for sub in _BATAS_ANGKA.split(bagian):
            if not sub or sub.isdigit():
                continue  # angka murni tidak membawa makna semantik
            token.extend(_pecah_gabungan(sub, kosakata))

    return " ".join(t for t in token if t)


def bangun_kosakata(targets) -> list[str]:
    """Kosakata pemecah: alias target + SLD domain sah + kata tempelan."""
    from src.scorers.rule import KATA_TEMPELAN

    kata: set[str] = set(KATA_TEMPELAN)
    for t in targets:
        kata.update(a.lower() for a in t.alias)
        for d in t.domain_sah:
            if sld := _extract(d).domain:
                kata.add(sld.lower())
        kata.update(w.lower() for w in re.findall(r"[A-Za-z]{3,}", t.nama_kanonik))
    return sorted((k for k in kata if len(k) >= 3), key=len, reverse=True)
