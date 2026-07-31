"""Ekstraksi CN + SAN dari sertifikat DER (spesifikasi bagian 3).

Data log CT kotor — sertifikat rusak atau aneh tidak boleh menghentikan
pipa: kegagalan parse mengembalikan None dan dihitung oleh pemanggil.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime

from cryptography import x509
from cryptography.x509.oid import ExtensionOID, NameOID


@dataclass(frozen=True)
class CertInfo:
    domains: frozenset[str]
    not_before: datetime | None
    not_after: datetime | None
    issuer: str
    serial_hash: str


def _normalize_domain(value: str) -> str | None:
    d = value.strip().lower().rstrip(".")
    if d.startswith("*."):
        d = d[2:]
    if not d or "." not in d or " " in d or "/" in d:
        return None
    return d


def parse_certificate(der: bytes) -> CertInfo | None:
    try:
        cert = x509.load_der_x509_certificate(der)
    except Exception:
        return None

    domains: set[str] = set()

    try:
        san = cert.extensions.get_extension_for_oid(
            ExtensionOID.SUBJECT_ALTERNATIVE_NAME
        )
        for name in san.value.get_values_for_type(x509.DNSName):
            if (d := _normalize_domain(name)) is not None:
                domains.add(d)
    except x509.ExtensionNotFound:
        pass
    except Exception:
        pass  # SAN rusak — lanjutkan dengan CN saja

    try:
        for attr in cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME):
            value = attr.value if isinstance(attr.value, str) else ""
            if (d := _normalize_domain(value)) is not None:
                domains.add(d)
    except Exception:
        pass

    try:
        not_before: datetime | None = cert.not_valid_before_utc
        not_after: datetime | None = cert.not_valid_after_utc
    except Exception:
        not_before = not_after = None

    try:
        issuer = cert.issuer.rfc4514_string()
    except Exception:
        issuer = "(issuer tidak terbaca)"

    # Precert dan sertifikat finalnya berbagi (issuer, serial) — hash ini
    # sekaligus menjadi kunci deduplikasi lintas log dan lintas pre/final.
    serial_hash = hashlib.sha256(
        f"{issuer}|{cert.serial_number:x}".encode()
    ).hexdigest()

    return CertInfo(
        domains=frozenset(domains),
        not_before=not_before,
        not_after=not_after,
        issuer=issuer,
        serial_hash=serial_hash,
    )
