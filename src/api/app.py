"""Dasbor + antarmuka pelabelan manual.

    python -m src.api.app
    # lalu buka http://127.0.0.1:8000

Sengaja tanpa SPA (spesifikasi bagian 5): HTML dirender di server, HTMX untuk
interaksi kecil. Tidak ada autentikasi — hanya untuk dijalankan lokal.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from src.config import get_settings
from src.api.queries import (
    get_candidate,
    list_candidates,
    ringkasan,
    target_list,
)
from src.db import ManualLabel, create_session_factory, utcnow

BASE_DIR = Path(__file__).resolve().parent.parent / "dashboard"
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(title="CT Phishing Monitor", docs_url=None, redoc_url=None)
_settings = get_settings()
_sf = create_session_factory(_settings.db_url)


@app.get("/", response_class=HTMLResponse)
def index(
    request: Request,
    sort_by: str = "rule",
    target: str = "",
    min_score: int = 0,
    label: str = "",
    only_live: bool = False,
    page: int = 1,
):
    per_page = 50
    with _sf() as s:
        kandidat, total = list_candidates(
            s,
            sort_by=sort_by,
            target=target or None,
            min_score=min_score,
            label=label or None,
            only_live=only_live,
            limit=per_page,
            offset=(page - 1) * per_page,
        )
        konteks = {
            "request": request,
            "kandidat": kandidat,
            "total": total,
            "page": page,
            "per_page": per_page,
            "halaman_akhir": max(1, -(-total // per_page)),
            "targets": target_list(s),
            "ringkasan": ringkasan(s),
            "sort_by": sort_by,
            "target": target,
            "min_score": min_score,
            "label": label,
            "only_live": only_live,
        }
    return templates.TemplateResponse(request=request, name="index.html", context=konteks)


@app.get("/domain/{domain_id}", response_class=HTMLResponse)
def detail(request: Request, domain_id: int):
    with _sf() as s:
        kandidat = get_candidate(s, domain_id)
    if kandidat is None:
        return HTMLResponse("<h1>404 — kandidat tidak ditemukan</h1>", status_code=404)
    return templates.TemplateResponse(
        request=request, name="detail.html", context={"k": kandidat}
    )


@app.get("/label", response_class=HTMLResponse)
def antrian_label(request: Request, min_score: int = 0):
    """Antrean pelabelan: yang sudah punya tangkapan layar dan belum berlabel."""
    with _sf() as s:
        kandidat, total = list_candidates(
            s, sort_by="rule", min_score=min_score, label="belum", limit=1
        )
        berikutnya = kandidat[0] if kandidat else None
        sisa = total
    if berikutnya is None:
        return templates.TemplateResponse(
            request=request, name="label_selesai.html", context={}
        )
    return templates.TemplateResponse(
        request=request, name="label.html", context={"k": berikutnya, "sisa": sisa}
    )


@app.post("/domain/{domain_id}/label")
def simpan_label(
    domain_id: int,
    label: str = Form(...),
    reason: str = Form(""),
    kembali: str = Form("/label"),
):
    if label not in {"phishing", "bukan", "tidak_pasti"}:
        return HTMLResponse("label tidak sah", status_code=400)
    with _sf() as s:
        existing = s.query(ManualLabel).filter(ManualLabel.domain_id == domain_id).first()
        if existing is None:
            s.add(
                ManualLabel(
                    domain_id=domain_id,
                    label=label,
                    reason=reason or None,
                    labeled_at=utcnow(),
                )
            )
        else:
            existing.label = label
            existing.reason = reason or None
            existing.labeled_at = utcnow()
        s.commit()
    return RedirectResponse(kembali, status_code=303)


@app.get("/metrik", response_class=HTMLResponse)
def metrik(request: Request, jalankan: bool = False):
    """Ringkasan + pemicu ekspor CSV keluaran bagian 10."""
    from src.export import EKSPORTIR

    settings = get_settings()
    out_dir = Path(settings.export_dir)
    dihasilkan: list[tuple[str, str, int]] = []
    if jalankan:
        with _sf() as s:
            for nama, fungsi in EKSPORTIR.items():
                path = fungsi(s, out_dir)
                n = sum(1 for _ in path.open(encoding="utf-8")) - 1
                dihasilkan.append((nama, str(path), n))

    berkas = []
    if out_dir.exists():
        for p in sorted(out_dir.glob("*.csv")):
            berkas.append((p.name, p.stat().st_size))

    with _sf() as s:
        konteks = {
            "request": request,
            "ringkasan": ringkasan(s),
            "dihasilkan": dihasilkan,
            "berkas": berkas,
            "out_dir": str(out_dir),
        }
    return templates.TemplateResponse(request=request, name="metrik.html", context=konteks)


@app.get("/screenshot/{domain_id}")
def screenshot(domain_id: int):
    with _sf() as s:
        kandidat = get_candidate(s, domain_id)
    if (
        kandidat is None
        or kandidat.verification is None
        or not kandidat.verification.screenshot_path
    ):
        return HTMLResponse("tidak ada tangkapan layar", status_code=404)
    path = Path(kandidat.verification.screenshot_path)
    if not path.exists():
        return HTMLResponse("berkas tangkapan layar hilang", status_code=404)
    return FileResponse(path, media_type="image/png")


def main() -> None:
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        app, host=settings.dashboard_host, port=settings.dashboard_port, log_level="info"
    )


if __name__ == "__main__":
    main()
