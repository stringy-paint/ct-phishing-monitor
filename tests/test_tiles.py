import pytest

from src.ingest.tiles import TILE_WIDTH, data_tile_url, encode_tile_index


def test_encode_contoh_spec():
    # Contoh persis dari c2sp.org/tlog-tiles
    assert encode_tile_index(1234067) == "x001/x234/067"


def test_encode_kasus_kecil():
    assert encode_tile_index(0) == "000"
    assert encode_tile_index(5) == "005"
    assert encode_tile_index(999) == "999"
    assert encode_tile_index(1000) == "x001/000"
    assert encode_tile_index(1234) == "x001/234"


def test_encode_negatif_ditolak():
    with pytest.raises(ValueError):
        encode_tile_index(-1)


def test_data_tile_url():
    base = "https://mon.contoh.org/2026h2/"
    assert data_tile_url(base, 0) == "https://mon.contoh.org/2026h2/tile/data/000"
    assert (
        data_tile_url(base, 1234067, width=17)
        == "https://mon.contoh.org/2026h2/tile/data/x001/x234/067.p/17"
    )


def test_data_tile_url_lebar_tidak_sah():
    with pytest.raises(ValueError):
        data_tile_url("https://x.org", 0, width=0)
    with pytest.raises(ValueError):
        data_tile_url("https://x.org", 0, width=TILE_WIDTH)
