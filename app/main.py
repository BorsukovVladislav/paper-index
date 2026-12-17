"""Local authenticated API for ranking, graph profiles and grounded answers."""
from collections import Counter
from contextlib import asynccontextmanager
import logging
import os
from secrets import compare_digest
from threading import BoundedSemaphore, Lock
from time import perf_counter
from typing import Literal
from urllib.error import URLError

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .engine import ROOT, TOPICS, release
from .generator import QwenGenerator
from .graph import Profiles, related_topics
from .index import Library

STATIC = ROOT / "app/static"
LOG = logging.getLogger("uvicorn.error")
AUTH = HTTPBasic()
SLOT = BoundedSemaphore(1)
COUNTS = Counter()
LOCK = Lock()
Profile = Literal["personal", "science", "math"]


def reader(credentials: HTTPBasicCredentials = Depends(AUTH)):
    if credentials.username != "reader" or not compare_digest(
            credentials.password.encode(), os.environ["INDEX_PASSWORD"].encode()):
        raise HTTPException(401, "Проверьте логин и пароль", headers={"WWW-Authenticate":"Basic"})


@asynccontextmanager
async def startup(app):
    state = app.state
    state.lib = Library()
    state.default = release(state.lib.sha)
    state.db = Profiles(state.lib.rank.papers, state.default)
    state.related = related_topics()
    state.generator = QwenGenerator()
    LOG.info("Indexed %s documents, %s chunks. Release: %s",
             len(state.lib.rank.ids), state.lib.db.count(), state.default)
    try:
        yield
    finally:
        state.db.driver.close()


app = FastAPI(title="Индекс · Научные публикации", version="2.0", lifespan=startup,
              docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
secure = [Depends(reader)]


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    mode: Literal["word", "dense", "mix", "year"]
    ratings: dict[str, Literal[1, -1]] = Field(default_factory=dict)
    weights: dict[str, int] = Field(default_factory=dict)
    saved: list[str] = Field(default_factory=list)


class Question(BaseModel):
    text: str = Field(min_length=4, max_length=300)


@app.middleware("http")
async def measure(request: Request, call_next):
    start = perf_counter()
    response = await call_next(request)
    with LOCK:
        COUNTS["requests"] += 1
        COUNTS["errors"] += int(response.status_code >= 500)
        COUNTS["total_ms"] += round(1000 * (perf_counter()-start), 2)
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/", include_in_schema=False, dependencies=secure)
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/docs", include_in_schema=False)
def docs():
    return get_swagger_ui_html(openapi_url="/openapi.json", title="Индекс · Swagger UI",
                               swagger_js_url="/static/swagger-ui-bundle.js",
                               swagger_css_url="/static/swagger-ui.css",
                               swagger_favicon_url="/static/favicon-32x32.png")


@app.get("/health", tags=["Состояние"], summary="Готовность каталога и моделей")
def health():
    s = app.state
    try:
        s.db.driver.verify_connectivity()
        count = s.lib.db.count()
    except Exception as exc:
        LOG.exception("Storage unavailable")
        raise HTTPException(503, "Хранилище недоступно") from exc
    try:
        online = s.generator.health()
    except (OSError, ValueError, KeyError):
        online = False
    return dict(status="ok" if online else "degraded", neo4j=True, qwen=online,
                publications=len(s.lib.rank.ids), fragments=count, dimension=s.lib.rank.vectors.shape[1],
                mode=s.default, catalog=s.lib.sha)


@app.get("/metrics", tags=["Состояние"], dependencies=secure, summary="Счётчики запросов и кэша")
def metrics():
    with LOCK:
        return dict(COUNTS, cache=app.state.lib.search.cache_info()._asdict())


@app.get("/catalog", tags=["Каталог"], dependencies=secure, summary="Публикации и связи тем из OWL")
def catalog():
    s = app.state
    return dict(papers=s.lib.rank.papers, topics=TOPICS, related=s.related, default=s.default)


@app.get("/profiles/{name}", tags=["Читатели"], dependencies=secure, summary="Загрузить профиль из Neo4j")
def profile(name: Profile):
    return app.state.db.get(name)


def validate(state):
    if (set(state.weights)-TOPICS.keys() or any(not 0 <= v <= 5 for v in state.weights.values())
            or (set(state.ratings)|set(state.saved))-app.state.lib.rank.ids.keys()
            or len(set(state.saved)) != len(state.saved)):
        raise HTTPException(422, "Проверьте рубрики, веса и идентификаторы")


@app.put("/profiles/{name}", tags=["Читатели"], dependencies=secure, summary="Записать оценки, интересы и закладки")
def update(name: Profile, state: Preferences):
    validate(state)
    app.state.db.put(name, state.model_dump())
    return {"ok": True}


@app.get("/recommendations/{name}", tags=["Читатели"], dependencies=secure,
         summary="Ранжировать непросмотренные публикации")
def recommendations(name: Profile):
    state = profile(name)
    return app.state.lib.rank.rank(state["ratings"], state["weights"], state["mode"])


@app.post("/search", tags=["Каталог"], dependencies=secure, summary="Найти фрагменты по вопросу")
def search(question: Question):
    if len(question.text.strip()) < 4:
        raise HTTPException(422, "Слишком короткий запрос")
    return app.state.lib.search(question.text.strip())


@app.post("/ask", tags=["Каталог"], dependencies=secure, summary="Ответить по аннотациям с помощью Qwen")
def ask(question: Question):
    sources = search(question)
    if not SLOT.acquire(blocking=False):
        raise HTTPException(429, "Генератор занят, повторите запрос позже")
    try:
        result = app.state.generator.generate_structured(question.text.strip(), sources[:1])
        return dict(answer=result.answer, sources=sources, seconds=round(result.seconds, 3))
    except (URLError, OSError, KeyError, ValueError) as exc:
        LOG.warning("Generation unavailable: %s", type(exc).__name__)
        raise HTTPException(503, "Qwen недоступна. Поиск по каталогу продолжает работать.") from exc
    finally:
        SLOT.release()
