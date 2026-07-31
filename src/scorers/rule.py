"""Penilai A — aturan berbobot (spesifikasi bagian 7).

Bobot diambil persis dari tabel spesifikasi:

| Sinyal                                        | Bobot |
|-----------------------------------------------|-------|
| Nama merek di subdomain, bukan domain utama   |  30   |
| Kata tempelan berisiko                        |  20   |
| Jarak edit 1-2 dari domain sah                |  25   |
| Mengandung karakter homoglyph                 |  25   |
| TLD tidak lazim untuk institusi Indonesia     |  15   |
| Penerbit sertifikat gratis dan otomatis       |  10   |
| Masa berlaku sertifikat sangat pendek         |   5   |
| Kedalaman subdomain di atas 3                 |  10   |

Jumlah bobot maksimum adalah 140. Skor yang disimpan adalah jumlah bobot yang
menyala **dibatasi pada 100**, sedangkan jumlah mentahnya tetap dicatat di
``details_json`` bersama daftar sinyal — spesifikasi mewajibkan "simpan daftar
sinyal yang menyala, bukan hanya skor akhirnya", dan analisis Bab V perlu
melihat kombinasi sinyal, bukan sekadar angka.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime

import tldextract
from confusable_homoglyphs import confusables
from rapidfuzz.distance import DamerauLevenshtein

from src.filter.candidates import Target, decode_punycode

_extract = tldextract.TLDExtract(suffix_list_urls=())

# Bobot — jangan diubah tanpa mencatatnya di Bab III/IV.
BOBOT = {
    "merek_di_subdomain": 30,
    "kata_tempelan": 20,
    "jarak_edit": 25,
    "homoglyph": 25,
    "tld_tidak_lazim": 15,
    "penerbit_gratis": 10,
    "masa_berlaku_pendek": 5,
    "subdomain_dalam": 10,
}

# Daftar kata tempelan persis seperti tercantum di spesifikasi bagian 7.
KATA_TEMPELAN = (
    "login",
    "masuk",
    "verifikasi",
    "konfirmasi",
    "secure",
    "mobile",
    "update",
    "akun",
)

# Akhiran yang lazim dipakai institusi Indonesia. Selain ini dianggap
# tidak lazim — termasuk TLD murah yang lazim dipakai kampanye phishing.
SUFIKS_LAZIM = frozenset(
    {
        "id", "co.id", "go.id", "ac.id", "or.id", "sch.id", "net.id",
        "web.id", "my.id", "biz.id", "desa.id", "ponpes.id",
        "com", "net", "org",
    }
)

# Penerbit yang menerbitkan gratis dan otomatis (ACME/DV).
PENERBIT_GRATIS = (
    "let's encrypt",
    "lets encrypt",
    "zerossl",
    "google trust services",
    "buypass",
    "actalis",
    "ssl.com dv",
    "certum dv",
)

MASA_BERLAKU_PENDEK_HARI = 15
KEDALAMAN_SUBDOMAIN_MAKS = 3


@dataclass
class Signal:
    nama: str
    bobot: int
    bukti: str


@dataclass
class RuleVerdict:
    skor: int  # 0-100 (dibatasi)
    skor_mentah: int  # jumlah bobot tanpa pembatasan
    signals: list[Signal] = field(default_factory=list)

    def details(self) -> dict:
        return {
            "skor_mentah": self.skor_mentah,
            "bobot_maks": sum(BOBOT.values()),
            "sinyal": [
                {"nama": s.nama, "bobot": s.bobot, "bukti": s.bukti} for s in self.signals
            ],
        }


@dataclass(frozen=True)
class CertContext:
    """Konteks sertifikat untuk sinyal yang bergantung pada penerbitan."""

    issuer: str | None = None
    not_before: datetime | None = None
    not_after: datetime | None = None


def _has_homoglyph(domain: str) -> tuple[bool, str]:
    """Karakter homoglyph = campuran aksara atau karakter mirip Latin.

    Label punycode di-dekode dulu; domain ASCII murni tidak mungkin
    mengandung homoglyph lintas-aksara.
    """
    decoded_labels = []
    punycode = False
    for label in domain.split("."):
        if label.startswith("xn--"):
            punycode = True
            try:
                label = label.encode("ascii").decode("idna")
            except Exception:
                pass
        decoded_labels.append(label)
    decoded = ".".join(decoded_labels)

    if decoded.isascii() and not punycode:
        return False, ""

    try:
        if confusables.is_dangerous(decoded):
            aksara = sorted(
                {unicodedata.name(c, "?").split()[0] for c in decoded if not c.isascii()}
            )
            return True, f"{decoded} (aksara: {', '.join(aksara) or 'campuran'})"
    except Exception:
        pass

    if not decoded.isascii():
        return True, f"{decoded} (mengandung karakter non-ASCII)"
    return False, ""


class RuleScorer:
    def __init__(self, targets: list[Target]) -> None:
        self._targets = {t.target_id: t for t in targets}
        self._legal_by_target: dict[str, tuple[str, ...]] = {
            t.target_id: t.domain_sah for t in targets
        }
        # Token merek per target: alias + SLD domain sah.
        self._tokens_by_target: dict[str, tuple[str, ...]] = {}
        for t in targets:
            toks = set(t.alias)
            for d in t.domain_sah:
                if sld := _extract(d).domain:
                    toks.add(sld)
            self._tokens_by_target[t.target_id] = tuple(
                sorted((x for x in toks if len(x) >= 3), key=len, reverse=True)
            )
        self._all_legal: tuple[str, ...] = tuple(
            _extract(d).top_domain_under_public_suffix or d
            for t in targets
            for d in t.domain_sah
        )

    def score(
        self,
        domain: str,
        *,
        target_id: str | None = None,
        cert: CertContext | None = None,
    ) -> RuleVerdict:
        d = domain.strip().lower().rstrip(".")
        if d.startswith("*."):
            d = d[2:]
        cert = cert or CertContext()

        # Basis data menyimpan bentuk A-label (xn--...). Menilai bentuk itu
        # apa adanya membuat sinyal merek/kata tempelan/jarak edit dihitung
        # atas gibberish base36 — persis pada kelas serangan homoglyph IDN
        # yang paling ingin ditangkap. Karena itu sinyal leksikal dihitung
        # atas bentuk terdekode; bentuk mentah tetap dipakai untuk pelaporan
        # dan untuk deteksi homoglyph.
        d_leksikal = decode_punycode(d)
        ext = _extract(d_leksikal)
        sld = ext.domain
        subdomain = ext.subdomain
        registrable = ext.top_domain_under_public_suffix or d_leksikal
        # Akhiran diambil dari bentuk mentah: akhiran IDN seperti .xn--p1ai
        # memang tidak lazim untuk institusi Indonesia dan harus tetap terbaca.
        suffix = _extract(d).suffix

        signals: list[Signal] = []

        # 1. Nama merek muncul di subdomain, bukan di domain utama (30).
        tokens = self._tokens_by_target.get(target_id or "", ())
        if not tokens:
            tokens = tuple(
                tok for toks in self._tokens_by_target.values() for tok in toks
            )
        if subdomain:
            sub_l = subdomain.lower()
            for tok in tokens:
                if re.search(rf"(?<![a-z]){re.escape(tok)}(?![a-z])", sub_l) and not (
                    sld and re.search(rf"(?<![a-z]){re.escape(tok)}(?![a-z])", sld)
                ):
                    signals.append(
                        Signal(
                            "merek_di_subdomain",
                            BOBOT["merek_di_subdomain"],
                            f"'{tok}' pada subdomain '{subdomain}', domain utama '{sld}'",
                        )
                    )
                    break

        # 2. Kata tempelan berisiko (20).
        haystack = d_leksikal.replace(".", " ").replace("-", " ")
        ditemukan = [k for k in KATA_TEMPELAN if re.search(rf"(?<![a-z]){k}(?![a-z])", haystack)]
        if ditemukan:
            signals.append(
                Signal("kata_tempelan", BOBOT["kata_tempelan"], ", ".join(ditemukan))
            )

        # 3. Jarak edit 1-2 dari domain sah (25).
        pembanding = self._legal_by_target.get(target_id or "") or self._all_legal
        terdekat: tuple[int, str] | None = None
        for legal in pembanding:
            legal_reg = _extract(legal).top_domain_under_public_suffix or legal
            jarak = DamerauLevenshtein.distance(registrable, legal_reg, score_cutoff=2)
            if 1 <= jarak <= 2 and (terdekat is None or jarak < terdekat[0]):
                terdekat = (jarak, legal_reg)
        if terdekat:
            signals.append(
                Signal(
                    "jarak_edit",
                    BOBOT["jarak_edit"],
                    f"jarak {terdekat[0]} dari '{terdekat[1]}'",
                )
            )

        # 4. Karakter homoglyph (25).
        ada_homoglyph, bukti = _has_homoglyph(d)
        if ada_homoglyph:
            signals.append(Signal("homoglyph", BOBOT["homoglyph"], bukti))

        # 5. TLD tidak lazim untuk institusi Indonesia (15).
        if suffix and suffix not in SUFIKS_LAZIM:
            signals.append(
                Signal("tld_tidak_lazim", BOBOT["tld_tidak_lazim"], f".{suffix}")
            )

        # 6. Penerbit gratis dan otomatis (10).
        if cert.issuer:
            issuer_l = cert.issuer.lower()
            for penerbit in PENERBIT_GRATIS:
                if penerbit in issuer_l:
                    signals.append(
                        Signal("penerbit_gratis", BOBOT["penerbit_gratis"], cert.issuer)
                    )
                    break

        # 7. Masa berlaku sertifikat sangat pendek (5).
        if cert.not_before and cert.not_after:
            hari = (cert.not_after - cert.not_before).days
            if 0 <= hari <= MASA_BERLAKU_PENDEK_HARI:
                signals.append(
                    Signal("masa_berlaku_pendek", BOBOT["masa_berlaku_pendek"], f"{hari} hari")
                )

        # 8. Kedalaman subdomain di atas 3 (10).
        sub_mentah = _extract(d).subdomain
        kedalaman = len([p for p in sub_mentah.split(".") if p]) if sub_mentah else 0
        if kedalaman > KEDALAMAN_SUBDOMAIN_MAKS:
            signals.append(
                Signal("subdomain_dalam", BOBOT["subdomain_dalam"], f"kedalaman {kedalaman}")
            )

        mentah = sum(s.bobot for s in signals)
        return RuleVerdict(skor=min(100, mentah), skor_mentah=mentah, signals=signals)
