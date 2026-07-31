"""Parser checkpoint (signed note) log static-ct-api.

Format (c2sp.org/tlog-checkpoint):

    <origin>
    <tree size, desimal>
    <root hash, base64>
    [baris ekstensi opsional]
    <baris kosong>
    — <nama kunci> <tanda tangan base64>

Catatan metodologis: monitor ini TIDAK memverifikasi tanda tangan note.
Tujuan sistem adalah deteksi dini, bukan audit kriptografis log; ukuran
pohon yang keliru paling buruk membuat kita menunggu ubin yang belum ada.
Keputusan ini dicatat untuk Bab IV.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass


class CheckpointError(ValueError):
    pass


@dataclass(frozen=True)
class Checkpoint:
    origin: str
    tree_size: int
    root_hash_b64: str


def parse_checkpoint(text: str) -> Checkpoint:
    lines = text.split("\n")
    if len(lines) < 3:
        raise CheckpointError(f"checkpoint terlalu pendek: {text!r}")

    origin = lines[0].strip()
    if not origin:
        raise CheckpointError("baris origin kosong")

    try:
        tree_size = int(lines[1].strip())
    except ValueError as exc:
        raise CheckpointError(f"ukuran pohon bukan angka: {lines[1]!r}") from exc
    if tree_size < 0:
        raise CheckpointError(f"ukuran pohon negatif: {tree_size}")

    root = lines[2].strip()
    try:
        digest = base64.b64decode(root, validate=True)
    except Exception as exc:
        raise CheckpointError(f"root hash bukan base64: {root!r}") from exc
    if len(digest) != 32:
        raise CheckpointError(f"root hash bukan 32 byte: {len(digest)}")

    return Checkpoint(origin=origin, tree_size=tree_size, root_hash_b64=root)
