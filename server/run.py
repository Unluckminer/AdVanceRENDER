from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

# Wispbyte's Python web template launches `uvicorn run:app`. Keep the same
# entry point working for a direct `python run.py` launch too.
from app.bot import run_bot, bot
from app.db import init_db, close_db
from app.main import run
from app.web import app


@asynccontextmanager
async def lifespan(_app):
    await init_db()
    bot_task = asyncio.create_task(run_bot(), name="advance-discord-bot")
    try:
        yield
    finally:
        bot_task.cancel()
        try:
            await bot_task
        except asyncio.CancelledError:
            pass
        try:
            await bot.close()
        except Exception:
            pass
        try:
            await close_db()
        except Exception:
            pass


app.router.lifespan_context = lifespan


if __name__ == "__main__":
    run()
