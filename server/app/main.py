import asyncio, logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from . import database as db
from .config import *
from .security import RateLimit

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("advance")
tasks: list[asyncio.Task] = []

@asynccontextmanager
async def lifespan(app):
    miss = missing_config()
    if miss: log.error("FEHLENDE KONFIGURATION: %s", ", ".join(miss))
    if DB_URL:
        await db.init()
        if BOT_TOKEN:
            from .bot import bot
            from . import jobs
            tasks.extend([asyncio.create_task(bot.start(BOT_TOKEN)), asyncio.create_task(jobs.worker()), asyncio.create_task(jobs.scheduler())])
    yield
    for t in tasks: t.cancel()
    if BOT_TOKEN and DB_URL:
        from .bot import bot
        await bot.close()
    await db.close()

app = FastAPI(title="AdVance", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(RateLimit)
app.add_middleware(CORSMiddleware, allow_origins=[FRONTEND_URL] if FRONTEND_URL else [], allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type", "X-CSRF-Token"])

from .api import auth, ads, billing, dashboard, admin, media
for r in (auth.router, ads.router, billing.router, dashboard.router, admin.router, media.router): app.include_router(r)

@app.get("/health")
async def health(): return {"ok": True}

@app.get("/ready")
async def ready():
    from fastapi.responses import JSONResponse
    checks = {"missing_config": missing_config(), "database": False, "bot": False}
    try:
        await db.pool.fetchval("SELECT 1"); checks["database"] = True
    except Exception: pass
    try:
        from .bot import bot
        checks["bot"] = bot.ready_event.is_set()
    except Exception: pass
    ok = checks["database"] and checks["bot"] and not checks["missing_config"]
    return JSONResponse({"ready": ok, **checks}, status_code=200 if ok else 503)
