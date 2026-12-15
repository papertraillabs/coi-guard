"""FastAPI application entrypoint."""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from app.api import certs, portal, profiles, reminders, vendors
from app.core.config import settings
from app.db.session import init_db
from app.services.scheduler import periodic_expiry_loop

_STATIC_INDEX = Path(__file__).resolve().parent / "static" / "index.html"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    init_db()

    stop_event = asyncio.Event()
    scheduler_task = None
    if settings.enable_scheduler:
        scheduler_task = asyncio.create_task(periodic_expiry_loop(stop_event))
    try:
        yield
    finally:
        if scheduler_task is not None:
            stop_event.set()
            await scheduler_task


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="Open-source ACORD 25 Certificate of Insurance & vendor compliance tracker.",
    lifespan=lifespan,
)

app.include_router(profiles.router)
app.include_router(vendors.router)
app.include_router(portal.router)
app.include_router(certs.router)
app.include_router(reminders.router)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard():
    return _STATIC_INDEX.read_text(encoding="utf-8")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "extractor": settings.extractor_provider,
        "scheduler": settings.enable_scheduler,
    }
