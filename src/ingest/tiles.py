"""Alamat dan pengambilan ubin data static-ct-api.

Path ubin (c2sp.org/static-ct-api + c2sp.org/tlog-tiles):

    <monitoring>/tile/data/<N>[.p/<W>]

dengan <N> di-encode sebagai elemen path 3 digit; semua elemen kecuali yang
terakhir diberi awalan "x". Contoh: indeks 1234067 -> ``x001/x234/067``.
Ubin penuh berisi 256 entri; ubin parsial ``.p/<W>`` berisi W (1-255) entri.
"""

from __future__ import annotations

import httpx

TILE_WIDTH = 256


class TileNotFound(RuntimeError):
    pass


def encode_tile_index(n: int) -> str:
    if n < 0:
        raise ValueError(f"indeks ubin negatif: {n}")
    s = str(n)
    if len(s) % 3:
        s = s.zfill(len(s) + (3 - len(s) % 3))
    groups = [s[i : i + 3] for i in range(0, len(s), 3)]
    return "/".join([f"x{g}" for g in groups[:-1]] + [groups[-1]])


def data_tile_url(monitoring_url: str, tile_index: int, width: int | None = None) -> str:
    base = monitoring_url.rstrip("/")
    url = f"{base}/tile/data/{encode_tile_index(tile_index)}"
    if width is not None:
        if not 1 <= width <= TILE_WIDTH - 1:
            raise ValueError(f"lebar ubin parsial tidak sah: {width}")
        url += f".p/{width}"
    return url


async def fetch_data_tile(
    client: httpx.AsyncClient,
    monitoring_url: str,
    tile_index: int,
    tree_size: int,
) -> bytes:
    """Ambil satu ubin data. Mengembalikan byte mentah entry bundle.

    Untuk ubin terakhir (belum penuh menurut checkpoint) dicoba ubin parsial
    lebih dulu; bila 404 (mis. log sudah bertambah dan ubin penuhnya terbit),
    jatuh ke ubin penuh. Kompresi gzip ditangani httpx lewat Content-Encoding.
    """
    full_tiles, remainder = divmod(tree_size, TILE_WIDTH)
    if tile_index > full_tiles or (tile_index == full_tiles and remainder == 0):
        raise TileNotFound(
            f"ubin {tile_index} belum ada pada pohon berukuran {tree_size}"
        )

    if tile_index < full_tiles:
        urls = [data_tile_url(monitoring_url, tile_index)]
    else:
        urls = [
            data_tile_url(monitoring_url, tile_index, width=remainder),
            data_tile_url(monitoring_url, tile_index),
        ]

    last_status: int | None = None
    for url in urls:
        resp = await client.get(url)
        if resp.status_code == 200:
            return resp.content
        last_status = resp.status_code
        if resp.status_code == 404:
            continue
        resp.raise_for_status()

    raise TileNotFound(
        f"ubin {tile_index} tidak ditemukan (status terakhir {last_status})"
    )
