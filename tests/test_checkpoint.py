import base64

import pytest

from src.ingest.checkpoint import CheckpointError, parse_checkpoint

_ROOT = base64.b64encode(b"\x11" * 32).decode()

_VALID = (
    "contoh.log/2026h2\n"
    "12345678\n"
    f"{_ROOT}\n"
    "\n"
    "— contoh.log/2026h2 AAAABBBBcccc\n"
)


def test_checkpoint_valid():
    cp = parse_checkpoint(_VALID)
    assert cp.origin == "contoh.log/2026h2"
    assert cp.tree_size == 12345678
    assert cp.root_hash_b64 == _ROOT


def test_checkpoint_ukuran_bukan_angka():
    with pytest.raises(CheckpointError):
        parse_checkpoint("origin\nbukan-angka\n" + _ROOT + "\n")


def test_checkpoint_terlalu_pendek():
    with pytest.raises(CheckpointError):
        parse_checkpoint("origin\n123")


def test_checkpoint_root_bukan_base64():
    with pytest.raises(CheckpointError):
        parse_checkpoint("origin\n123\n!!!bukan-base64!!!\n")
