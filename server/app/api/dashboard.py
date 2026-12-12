from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Optional
from .. import database as db
from ..config import PLANS, MIN_MEMBERS
from ..security import current_user
from ..services.ads import cooldown_remaining
from ..utils import ser

router = APIRouter(prefix="/api")

@router.get("/plans")
async def plans(): return PLANS

@router.get("/stats")
async def stats(u=Depends(current_user)):
    uid = u["discord_id"]
    a = await db.pool.fetchrow("""SELECT count(*) FILTER (WHERE status='active' AND NOT is_private)::int AS active_ads, count(*)::int AS total_ads FROM ads WHERE owner_id=$1 AND status<>'removed'""", uid)
    p = await db.pool.fetchrow("""SELECT count(*) FILTER (WHERE p.status='sent')::int AS publications, COALESCE(sum(p.reach) FILTER (WHERE p.status='sent'),0)::int AS estimated_reach,
        count(DISTINCT p.target_guild_id) FILTER (WHERE p.status='sent')::int AS servers_reached FROM publications p JOIN ads a ON a.id=p.ad_id WHERE a.owner_id=$1""", uid)
    k = await db.pool.fetchrow("SELECT count(*)::int AS clicks, count(DISTINCT clicker_id)::int AS unique_clickers FROM ad_clicks k JOIN ads a ON a.id=k.ad_id WHERE a.owner_id=$1", uid)
    daily = await db.pool.fetch("""SELECT date_trunc('day', p.created_at)::date AS day, count(*)::int AS publications, COALESCE(sum(p.reach),0)::int AS estimated_reach
        FROM publications p JOIN ads a ON a.id=p.ad_id WHERE a.owner_id=$1 AND p.status='sent' AND p.created_at>now()-interval '30 days' GROUP BY 1 ORDER BY 1""", uid)
    used = await db.pool.fetchval("SELECT count(*)::int FROM push_log WHERE user_id=$1 AND created_at>=date_trunc('day', now() AT TIME ZONE 'utc') AT TIME ZONE 'utc'", uid)
    return {**a, **p, **k, "daily": [ser(d) for d in daily], "cooldown_remaining_s": await cooldown_remaining(uid, u["plan"]),
            "pushes_today": used, "daily_limit": PLANS[u["plan"]]["daily_ads"], "plan": u["plan"],
            "note": "estimated_reach = Summe der Mitgliederzahlen der Zielserver (Schaetzung, keine echten Impressionen)."}

@router.get("/guilds")
async def my_guilds(u=Depends(current_user)):
    rows = await db.pool.fetch("""SELECT ug.guild_id,COALESCE(g.name,'Discord server') AS name,COALESCE(g.member_count,0)::int AS member_count,
        g.ad_channel_id,g.admin_role_id,COALESCE(g.enabled,false) AS enabled,COALESCE(g.problems,ARRAY[]::text[]) AS problems,
        COALESCE(g.banned,false) AS banned,COALESCE(g.bot_present,false) AS bot_present
        FROM user_guilds ug LEFT JOIN guilds g USING (guild_id)
        WHERE ug.user_id=$1 AND ug.can_manage ORDER BY COALESCE(g.name,'Discord server')""", u["discord_id"])
    return {"min_members": MIN_MEMBERS, "guilds": [ser(r) for r in rows]}

@router.get("/autopublish")
async def my_autopublish(u=Depends(current_user)):
    return [ser(r) for r in await db.pool.fetch("SELECT * FROM autopublish WHERE user_id=$1 ORDER BY id", u["discord_id"])]


class AP(BaseModel):
    ad_id: int
    interval_minutes: int = Field(ge=1, le=10080)

@router.post("/autopublish")
async def ap_set(b: AP, u=Depends(current_user)):
    plan = PLANS[u["plan"]]
    if "autopublish" not in plan["features"]: raise HTTPException(403, "plan_feature_autopublish")
    if b.interval_minutes < plan["cooldown_min"]: raise HTTPException(422, f"interval_too_short:{plan['cooldown_min']}")
    if not await db.pool.fetchval("SELECT 1 FROM ads WHERE id=$1 AND owner_id=$2 AND NOT is_private AND status='active'", b.ad_id, u["discord_id"]): raise HTTPException(409, "autopublish_requires_active_ad")
    await db.pool.execute("""INSERT INTO autopublish(user_id,ad_id,interval_minutes) VALUES($1,$2,$3)
        ON CONFLICT (ad_id) DO UPDATE SET interval_minutes=$3, active=true, next_run=now(), last_error=NULL""", u["discord_id"], b.ad_id, b.interval_minutes)
    return {"ok": True}

@router.post("/autopublish/{ad_id}/{action}")
async def ap_toggle(ad_id: int, action: str, u=Depends(current_user)):
    if action not in ("pause", "resume"): raise HTTPException(404, "not_found")
    if action == "resume" and "autopublish" not in PLANS[u["plan"]]["features"]: raise HTTPException(403, "plan_feature_autopublish")
    if action == "resume" and not await db.pool.fetchval("SELECT 1 FROM ads WHERE id=$1 AND owner_id=$2 AND NOT is_private AND status='active'", ad_id, u["discord_id"]):
        raise HTTPException(409, "autopublish_requires_active_ad")
    result = await db.pool.execute("UPDATE autopublish SET active=$3, next_run=now(), last_error=NULL WHERE ad_id=$1 AND user_id=$2", ad_id, u["discord_id"], action == "resume")
    if result == "UPDATE 0": raise HTTPException(404, "not_found")
    return {"ok": True}

@router.delete("/autopublish/{ad_id}")
async def ap_delete(ad_id: int, u=Depends(current_user)):
    await db.pool.execute("DELETE FROM autopublish WHERE ad_id=$1 AND user_id=$2", ad_id, u["discord_id"]); return {"ok": True}


@router.post("/guilds/rescan")
async def rescan(u=Depends(current_user)):
    """Liest Mitgliederzahl, Kanal, Rechte und Rolle sofort neu ein."""
    from ..bot import bot, refresh_guild
    ids = [r["guild_id"] for r in await db.pool.fetch("SELECT g.guild_id FROM user_guilds ug JOIN guilds g USING (guild_id) WHERE ug.user_id=$1 AND ug.can_manage AND g.bot_present", u["discord_id"])]
    n = 0
    for gid in ids:
        g = bot.get_guild(gid)
        if g: await refresh_guild(g); n += 1
    return {"scanned": n}


class GuildSetupIn(BaseModel):
    channel_id: int = Field(gt=0)
    admin_role_id: int = Field(gt=0)

async def _managed_guild(guild_id: int, user_id: int):
    allowed = await db.pool.fetchval(
        "SELECT 1 FROM user_guilds WHERE user_id=$1 AND guild_id=$2 AND can_manage",
        user_id, guild_id,
    )
    if not allowed:
        raise HTTPException(403, "guild_not_manageable")
    from ..bot import bot
    guild = bot.get_guild(guild_id)
    if guild is None:
        raise HTTPException(404, "bot_not_in_guild")
    return guild

@router.get("/guilds/{guild_id}/options")
async def guild_setup_options(guild_id: int, u=Depends(current_user)):
    guild = await _managed_guild(guild_id, u["discord_id"])
    channels = []
    for channel in guild.text_channels:
        perms = channel.permissions_for(guild.me)
        channels.append({
            "id": channel.id,
            "name": channel.name,
            "ready": bool(perms.view_channel and perms.send_messages and perms.embed_links),
            "problems": [name for name, ok in (("View channel", perms.view_channel), ("Send messages", perms.send_messages), ("Embed links", perms.embed_links)) if not ok],
        })
    roles = [{"id": role.id, "name": role.name, "position": role.position}
             for role in sorted(guild.roles, key=lambda x: x.position, reverse=True)
             if role.id != guild.id and not role.managed]
    return {"guild_id": guild.id, "name": guild.name, "channels": channels, "roles": roles}

@router.post("/guilds/{guild_id}/setup")
async def save_guild_setup(guild_id: int, body: GuildSetupIn, u=Depends(current_user)):
    guild = await _managed_guild(guild_id, u["discord_id"])
    channel = guild.get_channel(body.channel_id)
    role = guild.get_role(body.admin_role_id)
    if channel is None or not hasattr(channel, "permissions_for"):
        raise HTTPException(422, "invalid_ad_channel")
    if role is None or role.managed or role.id == guild.id:
        raise HTTPException(422, "invalid_admin_role")
    perms = channel.permissions_for(guild.me)
    missing = [name for name, ok in (("view_channel", perms.view_channel), ("send_messages", perms.send_messages), ("embed_links", perms.embed_links)) if not ok]
    if missing:
        raise HTTPException(422, "bot_missing_permissions:" + ", ".join(missing))
    await db.pool.execute("""INSERT INTO guilds(guild_id,name,member_count,ad_channel_id,admin_role_id,bot_present)
        VALUES($1,$2,$3,$4,$5,true)
        ON CONFLICT(guild_id) DO UPDATE SET name=$2,member_count=$3,ad_channel_id=$4,admin_role_id=$5,bot_present=true""",
        guild.id, guild.name, guild.member_count or 0, channel.id, role.id)
    from ..bot import refresh_guild
    problems = await refresh_guild(guild)
    row = await db.pool.fetchrow("SELECT guild_id,name,member_count,ad_channel_id,admin_role_id,enabled,problems,banned FROM guilds WHERE guild_id=$1", guild.id)
    return {"guild": ser(row), "problems": problems}
