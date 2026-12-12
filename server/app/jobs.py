import asyncio, logging
from datetime import datetime, timedelta, timezone
import discord
from . import database as db
from .bot import bot, build_message, refresh_guild
from .config import PLANS, PER_GUILD_PER_DAY, REACH_HARD_CAP_FACTOR
from .services import ads as ads_svc

log = logging.getLogger("advance.jobs")

async def send_one(g, ad, push_id):
    ch = bot.get_channel(g["ad_channel_id"]) if g["ad_channel_id"] else None
    status, err, mid, reach = "failed", None, None, 0
    try:
        if not ch: raise RuntimeError("channel_missing")
        embeds, view = build_message(ad, ad["id"])
        msg = await ch.send(embeds=embeds, view=view)
        status, mid, reach = "sent", msg.id, g["member_count"]
    except discord.Forbidden: err = "forbidden"
    except Exception as e: err = str(e)[:200]
    await db.pool.execute("""INSERT INTO publications(ad_id,push_id,target_guild_id,channel_id,message_id,status,error,reach) VALUES($1,$2,$3,$4,$5,$6,$7,$8)
        ON CONFLICT (push_id,target_guild_id) DO NOTHING""", ad["id"], push_id, g["guild_id"], g["ad_channel_id"], mid, status, err, reach)
    if status == "failed":
        guild = bot.get_guild(g["guild_id"])
        if guild: await refresh_guild(guild)
    return reach

async def distribute(p):
    ad = await db.pool.fetchrow("SELECT * FROM ads WHERE id=$1", p["ad_id"])
    if not ad or ad["status"] != "active" or ad["is_private"]: return
    origin = await db.pool.fetchrow("SELECT * FROM guilds WHERE guild_id=$1", ad["guild_id"])
    owner = await db.pool.fetchrow("SELECT plan FROM users WHERE discord_id=$1", ad["owner_id"])
    if not origin or not owner: return
    plan_cap = origin["member_count"] * PLANS[owner["plan"]]["reach_mult"]
    target = min(int(ad["requested_reach"] or plan_cap), int(plan_cap))
    if REACH_HARD_CAP_FACTOR: target = min(target, origin["member_count"] * REACH_HARD_CAP_FACTOR)
    done = await db.pool.fetchval("SELECT COALESCE(sum(reach),0) FROM publications WHERE push_id=$1 AND status='sent'", p["push_id"])
    candidate_ids = p.get("candidate_ids")
    if candidate_ids:
        cands = await db.pool.fetch("""SELECT * FROM guilds g WHERE g.guild_id=ANY($5::bigint[])
            AND g.enabled AND NOT g.banned AND g.bot_present AND g.guild_id<>$1
            AND NOT EXISTS (SELECT 1 FROM publications x WHERE x.target_guild_id=g.guild_id AND x.ad_id=$2 AND x.created_at>now()-interval '12 hours')
            AND NOT EXISTS (SELECT 1 FROM publications x WHERE x.push_id=$3 AND x.target_guild_id=g.guild_id)
            AND (SELECT count(*) FROM publications x WHERE x.target_guild_id=g.guild_id AND x.status='sent' AND x.created_at>now()-interval '1 day')<$4
            ORDER BY array_position($5::bigint[],g.guild_id)""",
            origin["guild_id"], ad["id"], p["push_id"], PER_GUILD_PER_DAY, candidate_ids)
    else:  # Existing queued jobs created before candidate preflight was added.
        cands = await db.pool.fetch("""SELECT * FROM guilds g WHERE g.enabled AND NOT g.banned AND g.bot_present AND g.guild_id<>$1
            AND NOT EXISTS (SELECT 1 FROM publications x WHERE x.target_guild_id=g.guild_id AND x.ad_id=$2 AND x.created_at>now()-interval '12 hours')
            AND NOT EXISTS (SELECT 1 FROM publications x WHERE x.push_id=$3 AND x.target_guild_id=g.guild_id)
            AND (SELECT count(*) FROM publications x WHERE x.target_guild_id=g.guild_id AND x.status='sent' AND x.created_at>now()-interval '1 day')<$4
            ORDER BY random() LIMIT 200""", origin["guild_id"], ad["id"], p["push_id"], PER_GUILD_PER_DAY)
    for g in cands:
        if done >= target: break
        done += await send_one(g, ad, p["push_id"])
        await asyncio.sleep(1.2)  # Rate-Limit-Schonung
    log.info("push %s fertig: geschaetzte Reichweite %s / Ziel %.0f", p["push_id"], done, target)

HANDLERS = {"distribute": distribute}

async def claim():
    return await db.pool.fetchrow("""UPDATE jobs SET status='running', locked_at=now(), attempts=attempts+1
        WHERE id=(SELECT id FROM jobs WHERE status='queued' AND run_at<=now() ORDER BY run_at,id LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *""")

async def worker():
    await bot.ready_event.wait()
    while True:
        try:
            job = await claim()
            if not job: await asyncio.sleep(3); continue
            try:
                await HANDLERS[job["kind"]](job["payload"])
                await db.pool.execute("UPDATE jobs SET status='done', locked_at=NULL WHERE id=$1", job["id"])
            except Exception as e:
                log.exception("job %s failed", job["id"])
                await db.pool.execute("""UPDATE jobs SET status=CASE WHEN attempts>=5 THEN 'failed' ELSE 'queued' END,
                    run_at=now()+make_interval(secs => attempts*60), last_error=$2, locked_at=NULL WHERE id=$1""", job["id"], str(e)[:300])
        except Exception:
            log.exception("worker loop error"); await asyncio.sleep(10)

async def scheduler():
    await bot.ready_event.wait()
    tick = 0
    while True:
        try:
            await db.pool.execute("UPDATE jobs SET status='queued', locked_at=NULL WHERE status='running' AND locked_at<now()-interval '5 minutes'")
            async with db.pool.acquire() as c, c.transaction():
                due = await c.fetch("SELECT * FROM autopublish WHERE active AND next_run<=now() ORDER BY next_run,id LIMIT 20 FOR UPDATE SKIP LOCKED")
                for a in due:
                    u = await c.fetchrow("SELECT plan FROM users WHERE discord_id=$1", a["user_id"])
                    if not u or "autopublish" not in PLANS[u["plan"]]["features"]:
                        await c.execute("UPDATE autopublish SET active=false, last_error='Plan ohne AutoPublish' WHERE id=$1", a["id"]); continue
                    ad = await c.fetchrow("SELECT status,is_private FROM ads WHERE id=$1 AND owner_id=$2", a["ad_id"], a["user_id"])
                    if not ad or ad["is_private"] or ad["status"] != "active":
                        await c.execute("UPDATE autopublish SET active=false, last_error='Anzeige pausiert oder nicht mehr öffentlich' WHERE id=$1", a["id"]); continue
                    try:
                        await ads_svc.enqueue_push(a["user_id"], a["ad_id"], "auto")
                        await c.execute("UPDATE autopublish SET last_run=now(), last_error=NULL, next_run=now()+make_interval(mins => $2) WHERE id=$1", a["id"], a["interval_minutes"])
                    except ads_svc.PushError as e:
                        wait = e.retry_after or a["interval_minutes"] * 60
                        await c.execute("UPDATE autopublish SET last_error=$2, next_run=now()+make_interval(secs => $3) WHERE id=$1", a["id"], e.msg, float(wait))
            tick += 1
            if tick % 10 == 0:  # ca. alle 5 Min (Mitgliederzahlen aktuell halten)
                for g in list(bot.guilds): await refresh_guild(g)
                await db.pool.execute("DELETE FROM sessions WHERE expires_at<now()")
            if tick % 20 == 0:  # ca. alle 10 Min; löscht nur ungenutzte Uploads älter als 24h
                from .api.media import cleanup_orphans
                removed = await cleanup_orphans()
                if removed: log.info("cleaned up %s abandoned media uploads", removed)
        except Exception:
            log.exception("scheduler error")
        await asyncio.sleep(30)
