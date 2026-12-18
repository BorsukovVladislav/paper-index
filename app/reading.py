"""On-demand access to the publisher PDFs listed in the local catalog."""
from http.client import HTTPException as HTTPClientError
import json
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler

from fastapi import APIRouter, HTTPException, Response

router = APIRouter()
SOURCES = json.loads((Path(__file__).parent / "static/reading.json").read_text(encoding="utf-8"))
HOSTS = {"crm.ics.org.ru", "ia.spcras.ru", "vestnik.susu.ru", "repository.kpi.kharkov.ua",
         "www.mathnet.ru", "cyberleninka.ru"}
LIMIT = 20 * 1024 * 1024
SLOTS = BoundedSemaphore(3)


class DirectOnly(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_pdf(url):
    address = urlsplit(url)
    if address.scheme != "https" or address.netloc not in HOSTS:
        raise ValueError("Invalid source")
    with build_opener(DirectOnly()).open(url, timeout=10) as stream:
        first = stream.read(5)
        if first != b"%PDF-":
            raise ValueError("Not a PDF")
        body = first + stream.read(LIMIT)
        if len(body) > LIMIT or b"%%EOF" not in body[-2048:]:
            raise ValueError("Oversized or incomplete PDF")
        return body


@router.get("/papers/{paper_id}/pdf", tags=["Каталог"], summary="Открыть PDF с сайта издателя",
            response_class=Response, responses={200: {"content": {"application/pdf": {}}}})
def publication_pdf(paper_id: str):
    url = SOURCES.get(paper_id, {}).get("pdf")
    if not url:
        raise HTTPException(404, "Для этой статьи нет прямой ссылки на PDF.")
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(429, "Уже открываются другие статьи. Повторите попытку позже.")
    try:
        body = read_pdf(url)
    except (ValueError, OSError, HTTPClientError) as err:
        raise HTTPException(502, "Не удалось загрузить PDF. Откройте статью на сайте издателя.") from err
    finally:
        SLOTS.release()
    return Response(body, media_type="application/pdf", headers={
        "Content-Disposition": "inline", "Cache-Control": "private, no-store",
        "Content-Security-Policy": "frame-ancestors 'self'"})
