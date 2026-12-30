"""FastAPI bootstrap: middleware, routers, and static frontend."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.api.routes.auth import router as auth_router
from app.api.routes.chat import router as chat_router
from app.api.routes.dataset import router as dataset_router
from app.api.routes.hadith import router as hadith_router
from app.api.routes.health import router as health_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.database.postgres import close_pool, get_pool
from app.providers.llm.ollama import OllamaProvider

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIR = PROJECT_ROOT / "frontend"
NO_STORE_PATHS = frozenset(
    {
        "/",
        "/index.html",
        "/chat",
        "/ayat",
        "/riwayat",
        "/pengaturan",
        "/masuk",
        "/hadis",
        "/api/v1/auth/me",
    }
)
MAX_REQUEST_BYTES = 16 * 1024
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' https://*.googleusercontent.com; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=(), payment=(), usb=()",
    "Cross-Origin-Opener-Policy": "same-origin",
}
HSTS_HEADER = "max-age=31536000; includeSubDomains"

configure_logging()
logger = logging.getLogger(__name__)
settings = get_settings()


async def _warm_ollama(current: Settings) -> None:
    if current.ollama_num_ctx < 4096:
        logger.warning(
            "ollama_num_ctx_below_recommended value=%s minimum=4096",
            current.ollama_num_ctx,
        )
    provider = OllamaProvider(
        current.ollama_base_url,
        current.ollama_model,
        current.request_timeout_seconds,
        num_ctx=current.ollama_num_ctx,
        keep_alive=current.ollama_keep_alive,
    )
    try:
        await provider.warm_up()
        logger.info("ollama_warmup_ready model=%s", current.ollama_model)
    except Exception:
        logger.info("ollama_warmup_unavailable model=%s", current.ollama_model)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    current = get_settings()
    if current.configured_for_rag:
        await get_pool(current)
    warmup_task: asyncio.Task[None] | None = None
    if current.llm_provider == "ollama" and current.ollama_warmup:
        warmup_task = asyncio.create_task(_warm_ollama(current))
    try:
        yield
    finally:
        if warmup_task is not None:
            warmup_task.cancel()
            with suppress(asyncio.CancelledError):
                await warmup_task
        await close_pool()


app = FastAPI(title="Qalbu API", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def prevent_stale_frontend(request: Request, call_next):
    response = await call_next(request)
    if request.url.path in NO_STORE_PATHS:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.middleware("http")
async def apply_security_headers(request: Request, call_next):
    content_length = request.headers.get("content-length")
    oversized = False
    if content_length is not None:
        try:
            oversized = int(content_length) > MAX_REQUEST_BYTES
        except ValueError:
            oversized = True
    if oversized:
        response: Response = JSONResponse(
            status_code=413,
            content={
                "detail": {
                    "code": "REQUEST_TOO_LARGE",
                    "message": "Permintaan terlalu besar.",
                }
            },
        )
    else:
        response = await call_next(request)
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if request.url.scheme == "https":
        response.headers.setdefault("Strict-Transport-Security", HSTS_HEADER)
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(dataset_router)
app.include_router(hadith_router)
app.include_router(health_router)


@app.get("/dataset", include_in_schema=False)
async def dataset_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "dataset.html")


@app.get("/hadis", include_in_schema=False)
async def hadith_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "hadis.html")


@app.get("/chat", include_in_schema=False)
async def chat_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "chat.html")


@app.get("/ayat", include_in_schema=False)
async def ayat_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "ayat.html")


@app.get("/riwayat", include_in_schema=False)
async def riwayat_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "riwayat.html")


@app.get("/pengaturan", include_in_schema=False)
async def pengaturan_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "pengaturan.html")


@app.get("/masuk", include_in_schema=False)
async def masuk_page() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "masuk.html")


@app.get("/dataset/verse/{surah}/{ayah}", include_in_schema=False)
async def dataset_verse_page(surah: int, ayah: int) -> FileResponse:
    return FileResponse(FRONTEND_DIR / "dataset-detail.html")


app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
