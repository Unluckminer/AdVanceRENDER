import json, logging, pathlib
import asyncpg
from .config import DB_URL
log = logging.getLogger("advance.db")
pool: asyncpg.Pool | None = None

async def _init(conn):
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")

async def init():
    global pool
    # statement_cache_size=0: noetig fuer Supabase Pooler (pgbouncer)
    pool = await asyncpg.create_pool(DB_URL, min_size=1, max_size=8, statement_cache_size=0, init=_init, command_timeout=30)
    await migrate()

async def migrate():
    async with pool.acquire() as c:
        await c.execute("SELECT pg_advisory_lock(727001)")
        try:
            await c.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz DEFAULT now())")
            done = {r["name"] for r in await c.fetch("SELECT name FROM schema_migrations")}
            for f in sorted(pathlib.Path(__file__).resolve().parent.parent.joinpath("migrations").glob("*.sql")):
                if f.name in done: continue
                async with c.transaction():
                    await c.execute(f.read_text("utf-8"))
                    await c.execute("INSERT INTO schema_migrations(name) VALUES($1)", f.name)
                log.info("migration applied: %s", f.name)
        finally:
            await c.execute("SELECT pg_advisory_unlock(727001)")

async def close():
    if pool: await pool.close()

async def audit(actor_id, action, target=None, meta=None):
    await pool.execute("INSERT INTO audit_log(actor_id,action,target,meta) VALUES($1,$2,$3,$4)", actor_id, action, target, meta)
