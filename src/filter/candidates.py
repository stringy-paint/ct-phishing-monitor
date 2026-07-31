"""Penyaring kandidat: pencocokan domain terhadap daftar target Indonesia.

Penyaring di titik masuk (spesifikasi bagian 6.1) — berorientasi recall:
tugasnya menyimpan semua yang *mungkin* menyaru, bukan memutuskan phishing.
Peringkat risiko adalah tugas ketiga penilai di tahap berikutnya.

Tiga jalur pencocokan:

1. **Token merek/alias** dengan batas non-huruf: ``(?<![a-z])token(?![a-z])``
   — cocok pada "m-bca.web.app", "bca88.top"; tidak cocok pada "perdana"
   (token "dana" diapit huruf). Token < 3 huruf diabaikan (terlalu bising),
   begitu pula token yang berada di dalam deret heksadesimal panjang
   (label acak sertifikat otomatis Azure/AWS).

2. **Jarak edit domain terdaftar utuh** vs domain sah utuh, mis.
   "tokopedla.com" vs "tokopedia.com".

3. **Jarak edit per label** vs label khas domain sah (SLD maupun subdomain
   khas seperti ``sscasn`` pada "sscasn.bkn.go.id").

Untuk label sah yang **pendek** (< 5 huruf, mis. "bri", "bca", "ui") jarak
edit tidak dipakai: pada ruang 3 huruf, tetangga berjarak 1 sebagian besar
adalah institusi sah lain ("bpn.go.id", "bnn.go.id" vs "bkn.go.id"). Sebagai
gantinya dipakai daftar varian *confusable* — substitusi karakter yang lazim
pada penyaruan (i/l/1, o/0, rn/m, ...), sehingga "brl.co.id" tertangkap
tetapi "bpn.go.id" tidak.

Domain sah target beserta subdomainnya BUKAN kandidat (dikecualikan).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import tldextract
import yaml
# Damerau-Levenshtein: transposisi dua huruf ("sscasn" -> "sscsan") dihitung
# satu operasi — pola typosquat yang sangat lazim dan luput dari Levenshtein.
from rapidfuzz.distance import DamerauLevenshtein

from src.filter.random_labels import looks_machine_generated

_MIN_TOKEN_LEN = 3
_MIN_FUZZY_LABEL_LEN = 5

# Substitusi yang lazim dipakai penyaru (dipakai hanya untuk label pendek).
# Versi ringkas; analisis homoglyph penuh adalah tugas Penilai A (Tahap 2).
_CONFUSABLES: dict[str, tuple[str, ...]] = {
    "i": ("l", "1", "j", "!"),
    "l": ("i", "1"),
    "1": ("i", "l"),
    "o": ("0", "q"),
    "0": ("o",),
    "m": ("n", "rn"),
    "n": ("m",),
    "u": ("v",),
    "v": ("u",),
    "w": ("vv",),
    "s": ("5", "z"),
    "a": ("4", "@"),
    "e": ("3",),
    "b": ("6",),
    "g": ("9", "q"),
    "t": ("7",),
    "c": ("k",),
    "k": ("c",),
}

# Offline: pakai snapshot Public Suffix List bawaan paket — deterministik
# dan tanpa lalu lintas jaringan tersembunyi (batas etika bagian 11).
_extract = tldextract.TLDExtract(suffix_list_urls=())


@dataclass(frozen=True)
class Target:
    target_id: str
    nama_kanonik: str
    domain_sah: tuple[str, ...]
    alias: tuple[str, ...]
    kategori: str


@dataclass(frozen=True)
class MatchResult:
    is_candidate: bool
    target_id: str | None = None
    reason: str | None = None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def load_targets(path: str | Path) -> list[Target]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"daftar target kosong atau bukan list: {path}")

    targets: list[Target] = []
    seen_ids: dict[str, str] = {}
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f"entri target ke-{i} bukan pemetaan: {item!r}")
        nama = str(item.get("nama_kanonik", "")).strip()
        if not nama:
            raise ValueError(f"entri target ke-{i} tidak punya nama_kanonik")
        domain_sah = item.get("domain_sah") or []
        if not isinstance(domain_sah, list) or not domain_sah:
            raise ValueError(f"{nama}: domain_sah wajib berupa list tidak kosong")
        alias = item.get("alias") or []
        if not isinstance(alias, list):
            raise ValueError(f"{nama}: alias harus berupa list")

        target_id = _slug(nama)
        # target_id adalah kunci atribusi di DB — tabrakan akan melebur dua
        # institusi menjadi satu identitas tanpa peringatan.
        if target_id in seen_ids:
            raise ValueError(
                f"target_id ganda {target_id!r}: {seen_ids[target_id]!r} dan {nama!r}"
            )
        seen_ids[target_id] = nama

        targets.append(
            Target(
                target_id=target_id,
                nama_kanonik=nama,
                domain_sah=tuple(str(d).lower() for d in domain_sah),
                alias=tuple(str(a).lower() for a in alias),
                kategori=str(item.get("kategori", "?")),
            )
        )
    return targets


def decode_punycode(domain: str) -> str:
    """Dekode label ``xn--`` untuk pencocokan.

    Label yang gagal didekode diganti penanda netral, **bukan** dikembalikan
    apa adanya. Alasannya penting: bentuk mentah sebuah A-label adalah
    ``xn--<ascii>-<ekor base36>``, dan ekor base36 itu kerap memuat rangkaian
    huruf yang kebetulan sama dengan token merek. Membiarkannya membuat
    ``xn--aerft-koc2588bca.ph`` (aslinya ``aeroflot.ph``) tercatat sebagai
    penyaruan BCA. Mencocokkan token pada ekor punycode tidak pernah benar.
    """
    labels = []
    for label in domain.split("."):
        if label.startswith("xn--"):
            try:
                label = label.encode("ascii").decode("idna")
            except Exception:
                label = "�"  # tak terbaca — jangan dipindai token
        labels.append(label)
    decoded = ".".join(labels)
    return unicodedata.normalize("NFKC", decoded)


# Nama lama dipertahankan untuk pemanggil internal.
_decode_punycode = decode_punycode


def _confusable_variants(label: str) -> set[str]:
    """Semua varian hasil SATU substitusi karakter confusable pada label."""
    out: set[str] = set()
    for i, ch in enumerate(label):
        for repl in _CONFUSABLES.get(ch, ()):
            out.add(label[:i] + repl + label[i + 1 :])
    out.discard(label)
    return out


class CandidateFilter:
    def __init__(self, targets: list[Target]) -> None:
        self._targets = targets

        # Pengecualian: domain sah + subdomainnya.
        self._legal: set[str] = set()
        for t in targets:
            self._legal.update(t.domain_sah)

        # Token -> target. Token diambil dari alias dan label khas domain sah.
        token_map: dict[str, str] = {}
        for t in targets:
            tokens = set(t.alias)
            for d in t.domain_sah:
                tokens.update(self._distinctive_labels(d))
            for tok in tokens:
                tok = tok.lower()
                if len(tok) < _MIN_TOKEN_LEN or not re.fullmatch(r"[a-z0-9-]+", tok):
                    continue
                # Bila dua target mengklaim token yang sama, yang pertama menang;
                # prioritas token terpanjang (danamon > dana) diatur oleh urutan
                # alternasi regex yang disortir menurun berdasarkan panjang.
                token_map.setdefault(tok, t.target_id)
        self._token_map = token_map
        if token_map:
            ordered = sorted(token_map, key=len, reverse=True)
            self._token_re: re.Pattern[str] | None = re.compile(
                r"(?<![a-z])(?:" + "|".join(map(re.escape, ordered)) + r")(?![a-z])"
            )
        else:
            # Alternasi kosong akan cocok dengan string kosong -> KeyError.
            self._token_re = None

        # Basis pembanding fuzzy: hanya label yang cukup panjang. Label pendek
        # ditangani lewat varian confusable (lihat docstring modul). Semua
        # perbandingan memakai bentuk terdaftar (registrable), bukan host utuh.
        self._legal_full: list[tuple[str, str]] = []
        self._short_variants: dict[str, str] = {}
        seen_full: set[str] = set()
        for t in targets:
            for d in t.domain_sah:
                ext = _extract(d)
                sld = ext.domain
                registrable = ext.top_domain_under_public_suffix or d
                if not sld or registrable in seen_full:
                    continue
                seen_full.add(registrable)
                if len(sld) >= _MIN_FUZZY_LABEL_LEN:
                    self._legal_full.append((registrable, t.target_id))
                else:
                    # Dikunci pada LABEL saja, bukan label+akhiran: penyaru
                    # justru jarang memakai akhiran yang sama dengan aslinya
                    # (brl.top, brl.com, bukan brl.co.id).
                    for variant in _confusable_variants(sld):
                        self._short_variants.setdefault(variant, t.target_id)

        self._legal_labels: list[tuple[str, str]] = []
        seen_labels: set[str] = set()
        for t in targets:
            for d in t.domain_sah:
                for label in self._distinctive_labels(d):
                    if len(label) >= _MIN_FUZZY_LABEL_LEN and label not in seen_labels:
                        seen_labels.add(label)
                        self._legal_labels.append((label, t.target_id))

    @staticmethod
    def _distinctive_labels(domain: str) -> list[str]:
        """Label khas sebuah domain sah: SLD + subdomain (mis. sscasn, dukcapil).

        Entri berbentuk host seperti "sscasn.bkn.go.id" akan kehilangan label
        paling khasnya bila hanya SLD yang diambil — "bkn" terlalu pendek dan
        gugur dari semua jalur fuzzy.
        """
        ext = _extract(domain)
        labels = [ext.domain] if ext.domain else []
        if ext.subdomain:
            labels.extend(p for p in ext.subdomain.split(".") if p and p != "www")
        return labels

    def match(self, domain: str) -> MatchResult:
        d = domain.strip().lower().rstrip(".")
        if d.startswith("*."):
            d = d[2:]
        if not d:
            return MatchResult(False)

        # 0. Domain sah dan subdomainnya bukan kandidat.
        if d in self._legal or any(d.endswith("." + legal) for legal in self._legal):
            return MatchResult(False)

        decoded = decode_punycode(d)
        # Bentuk mentah hanya dipindai bila memang tidak ada label punycode;
        # ekor base36 A-label bukan teks yang ditulis manusia.
        ada_punycode = any(l.startswith("xn--") for l in d.split("."))
        haystacks = (decoded,) if ada_punycode else ((d, decoded) if decoded != d else (d,))

        # 1. Token merek/alias.
        if self._token_re is not None:
            for haystack in haystacks:
                for m in self._token_re.finditer(haystack):
                    if looks_machine_generated(haystack, m.start(), m.end()):
                        continue  # token semu di dalam pengenal acak/heks/UUID
                    token = m.group(0)
                    return MatchResult(True, self._token_map[token], f"token:{token}")

        # 2. Jarak edit domain terdaftar utuh vs domain sah utuh.
        ext = _extract(d)
        registrable = ext.top_domain_under_public_suffix or d
        for legal, target_id in self._legal_full:
            cutoff = 1 if len(legal) < 10 else 2
            if (
                DamerauLevenshtein.distance(registrable, legal, score_cutoff=cutoff)
                <= cutoff
            ):
                return MatchResult(True, target_id, f"fuzzy_domain:{legal}")

        # 2b. Varian confusable untuk label sah pendek (bri -> brl, br1, ...).
        for candidate in {ext.domain, _extract(decoded).domain}:
            if candidate and (target_id := self._short_variants.get(candidate)):
                return MatchResult(True, target_id, f"confusable:{candidate}")

        # 3. Jarak edit per label vs label khas domain sah.
        for label in decoded.split("."):
            if len(label) < _MIN_FUZZY_LABEL_LEN:
                continue
            for legal_label, target_id in self._legal_labels:
                cutoff = 1 if len(legal_label) <= 7 else 2
                if (
                    DamerauLevenshtein.distance(label, legal_label, score_cutoff=cutoff)
                    <= cutoff
                ):
                    return MatchResult(True, target_id, f"fuzzy_label:{legal_label}")

        return MatchResult(False)
