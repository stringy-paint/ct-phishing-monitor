"""Uji parser biner entry bundle dengan vektor yang dibangun independen
(builder di sini sengaja terpisah dari parser agar saling memverifikasi)."""

import datetime

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from src.ingest.certs import parse_certificate
from src.ingest.entries import (
    PRECERT_ENTRY,
    X509_ENTRY,
    EntryParseError,
    parse_entry_bundle,
)


def _u(n: int, width: int) -> bytes:
    return n.to_bytes(width, "big")


def _opaque(data: bytes, len_width: int) -> bytes:
    return _u(len(data), len_width) + data


def _x509_entry(ts: int, der: bytes, chain: tuple[bytes, ...] = ()) -> bytes:
    return (
        _u(ts, 8)
        + _u(X509_ENTRY, 2)
        + _opaque(der, 3)
        + _opaque(b"", 2)  # extensions
        + _opaque(b"".join(chain), 2)
    )


def _precert_entry(
    ts: int, tbs: bytes, pre_der: bytes, chain: tuple[bytes, ...] = ()
) -> bytes:
    return (
        _u(ts, 8)
        + _u(PRECERT_ENTRY, 2)
        + (b"\xaa" * 32)  # issuer_key_hash
        + _opaque(tbs, 3)
        + _opaque(b"", 2)  # extensions
        + _opaque(pre_der, 3)
        + _opaque(b"".join(chain), 2)
    )


@pytest.fixture(scope="module")
def cert_der() -> bytes:
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.datetime(2026, 7, 1, tzinfo=datetime.timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "m-bri.contoh.com")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=90))
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.DNSName("m-bri.contoh.com"), x509.DNSName("*.liar.contoh.net")]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.DER)


def test_bundle_campuran(cert_der):
    fp = (b"\x01" * 32, b"\x02" * 32)
    bundle = _x509_entry(1000, cert_der, fp) + _precert_entry(
        2000, b"\x30\x03\x02\x01\x00", cert_der
    )
    entries = parse_entry_bundle(bundle)
    assert len(entries) == 2

    assert entries[0].entry_type == X509_ENTRY
    assert entries[0].timestamp_ms == 1000
    assert entries[0].cert_der == cert_der
    assert entries[0].chain_fingerprints == fp

    assert entries[1].entry_type == PRECERT_ENTRY
    assert entries[1].timestamp_ms == 2000
    assert entries[1].cert_der == cert_der  # pre_certificate, bukan TBS
    assert entries[1].chain_fingerprints == ()


def test_bundle_kosong():
    assert parse_entry_bundle(b"") == []


def test_data_terpotong_ditolak(cert_der):
    bundle = _x509_entry(1000, cert_der)
    with pytest.raises(EntryParseError):
        parse_entry_bundle(bundle[:-3])


def test_entry_type_tak_dikenal():
    with pytest.raises(EntryParseError):
        parse_entry_bundle(_u(0, 8) + _u(99, 2) + b"\x00" * 10)


def test_ekstraksi_domain_dari_cert(cert_der):
    info = parse_certificate(cert_der)
    assert info is not None
    assert "m-bri.contoh.com" in info.domains
    assert "liar.contoh.net" in info.domains  # wildcard dinormalkan
    assert info.not_before is not None
    assert len(info.serial_hash) == 64


def test_cert_rusak_mengembalikan_none():
    assert parse_certificate(b"\x30\x00bukan-cert") is None
