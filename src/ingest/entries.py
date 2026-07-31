"""Parser biner entry bundle (ubin data) static-ct-api.

Struktur per entri (c2sp.org/static-ct-api; TimestampedEntry dari RFC 6962
bagian 3.4; semua bilangan big-endian):

    struct {
        TimestampedEntry timestamped_entry;
        select (entry_type) {
            case x509_entry: Empty;
            case precert_entry: ASN.1Cert pre_certificate;
        };
        Fingerprint certificate_chain<0..2^16-1>;   // kelipatan 32 byte
    } TileLeaf;

    struct {
        uint64 timestamp;                 // milidetik epoch
        LogEntryType entry_type;          // uint16: 0=x509, 1=precert
        select (entry_type) {
            case x509_entry: ASN.1Cert;   // opaque<1..2^24-1>
            case precert_entry: PreCert;  // issuer_key_hash[32] + TBS opaque<1..2^24-1>
        } signed_entry;
        CtExtensions extensions;          // opaque<0..2^16-1>
    } TimestampedEntry;

Untuk precert, yang diparse sebagai sertifikat adalah ``pre_certificate``
(sertifikat pra-terbit utuh) — bukan TBSCertificate di signed_entry, karena
TBS tidak dapat dimuat sebagai sertifikat X.509 lengkap.
"""

from __future__ import annotations

from dataclasses import dataclass

X509_ENTRY = 0
PRECERT_ENTRY = 1

_FINGERPRINT_LEN = 32


class EntryParseError(ValueError):
    pass


@dataclass(frozen=True)
class TileEntry:
    timestamp_ms: int
    entry_type: int
    cert_der: bytes  # sertifikat daun (x509) atau precert utuh (precert)
    chain_fingerprints: tuple[bytes, ...]


class _Reader:
    __slots__ = ("_data", "_pos")

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    @property
    def eof(self) -> bool:
        return self._pos >= len(self._data)

    def take(self, n: int) -> bytes:
        if self._pos + n > len(self._data):
            raise EntryParseError(
                f"data terpotong pada offset {self._pos} (butuh {n} byte, "
                f"tersisa {len(self._data) - self._pos})"
            )
        b = self._data[self._pos : self._pos + n]
        self._pos += n
        return b

    def uint(self, n: int) -> int:
        return int.from_bytes(self.take(n), "big")

    def opaque(self, len_bytes: int) -> bytes:
        return self.take(self.uint(len_bytes))


def parse_entry_bundle(data: bytes) -> list[TileEntry]:
    """Parse seluruh entri dalam satu entry bundle. Ketat: data rusak
    memunculkan EntryParseError — pemanggil memutuskan melewati ubin itu."""
    r = _Reader(data)
    entries: list[TileEntry] = []

    while not r.eof:
        timestamp_ms = r.uint(8)
        entry_type = r.uint(2)

        if entry_type == X509_ENTRY:
            leaf_der = r.opaque(3)
        elif entry_type == PRECERT_ENTRY:
            r.take(_FINGERPRINT_LEN)  # issuer_key_hash — tidak dipakai monitor
            r.opaque(3)  # TBSCertificate — dilewati (lihat docstring)
        else:
            raise EntryParseError(f"entry_type tak dikenal: {entry_type}")

        r.opaque(2)  # CtExtensions — tidak dipakai

        if entry_type == PRECERT_ENTRY:
            cert_der = r.opaque(3)  # pre_certificate utuh
        else:
            cert_der = leaf_der

        chain_raw = r.opaque(2)
        if len(chain_raw) % _FINGERPRINT_LEN:
            raise EntryParseError(
                f"panjang rantai fingerprint bukan kelipatan 32: {len(chain_raw)}"
            )
        fingerprints = tuple(
            chain_raw[i : i + _FINGERPRINT_LEN]
            for i in range(0, len(chain_raw), _FINGERPRINT_LEN)
        )

        entries.append(
            TileEntry(
                timestamp_ms=timestamp_ms,
                entry_type=entry_type,
                cert_der=cert_der,
                chain_fingerprints=fingerprints,
            )
        )

    return entries
