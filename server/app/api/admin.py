from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from .. import database as db
from ..security import require_admin
from ..utils import ser

router = APIRouter(prefix="/api/admin")

@router.get("/stats")
async def stats(a=Depends(require_admin)):
    r = await db.pool.fetchrow("""SELECT (SELECT count(*) FROM guilds WHERE bot_present)::int AS servers, (SELECT count(*) FROM guilds WHERE bot_present AND enabled AND NOT banned)::int AS active_servers,
        (SELECT count(*) FROM guilds WHERE banned)::int AS banned_servers, (SELECT count(*) FROM ads WHERE status='active' AND NOT is_private)::int AS active_ads,
        (SELECT count(*) FROM publications WHERE status='sent')::int AS publications, (SELECT COALESCE(sum(reach),0) FROM publications WHERE status='sent')::int AS estimated_reach,
        (SELECT count(DISTINCT user_id) FROM sessions WHERE last_seen>now()-interval '5 minutes')::int AS online_users,
        (SELECT count(*) FROM reports WHERE status='open')::int AS open_reports""")
    return ser(r)

@router.get("/guilds")
async def guilds(a=Depends(require_admin)):
    return [ser(r) for r in await db.pool.fetch("SELECT * FROM guilds ORDER BY member_count DESC LIMIT 500")]

class BanIn(BaseModel): banned: bool

@router.post("/guilds/{gid}/ban")
async def ban_guild(gid: int, b: BanIn, a=Depends(require_admin)):
    if await db.pool.execute("UPDATE guilds SET banned=$2 WHERE guild_id=$1", gid, b.banned) == "UPDATE 0": raise HTTPException(404, "not_found")
    await db.audit(a["discord_id"], "guild_ban" if b.banned else "guild_unban", str(gid)); return {"ok": True}

@router.post("/users/{uid}/ban")
async def ban_user(uid: int, b: BanIn, a=Depends(require_admin)):
    await db.pool.execute("UPDATE users SET banned=$2 WHERE discord_id=$1", uid, b.banned)
    if b.banned: await db.pool.execute("DELETE FROM sessions WHERE user_id=$1", uid)
    await db.audit(a["discord_id"], "user_ban" if b.banned else "user_unban", str(uid)); return {"ok": True}

@router.get("/ads")
async def ads(q: str = "", a=Depends(require_admin)):
    rows = await db.pool.fetch("SELECT * FROM ads WHERE status<>'removed' AND NOT is_private AND ($1='' OR headline ILIKE '%'||$1||'%' OR description ILIKE '%'||$1||'%' OR id::text=$1) ORDER BY created_at DESC LIMIT 200", q)
    return [ser(r) for r in rows]

@router.delete("/ads/{ad_id}")
async def remove_ad(ad_id: int, a=Depends(require_admin)):
    await db.pool.execute("UPDATE ads SET status='removed' WHERE id=$1", ad_id)
    await db.audit(a["discord_id"], "ad_remove", str(ad_id)); return {"ok": True}

@router.get("/reports")
async def reports(status: Literal["open", "closed"] = "open", a=Depends(require_admin)):
    return [ser(r) for r in await db.pool.fetch("""SELECT r.*, ad.headline, ad.description FROM reports r LEFT JOIN ads ad ON ad.id=r.ad_id WHERE r.status=$1 ORDER BY r.created_at DESC LIMIT 200""", status)]

class CloseIn(BaseModel): action: Literal["dismiss", "remove_ad", "ban_guild"]

@router.post("/reports/{rid}/close")
async def close_report(rid: int, b: CloseIn, a=Depends(require_admin)):
    r = await db.pool.fetchrow("SELECT * FROM reports WHERE id=$1", rid)
    if not r: raise HTTPException(404, "not_found")
    if b.action == "remove_ad" and r["ad_id"]: await db.pool.execute("UPDATE ads SET status='removed' WHERE id=$1", r["ad_id"])
    if b.action == "ban_guild" and r["origin_guild_id"]: await db.pool.execute("UPDATE guilds SET banned=true WHERE guild_id=$1", r["origin_guild_id"])
    await db.pool.execute("UPDATE reports SET status='closed', resolution=$2, closed_by=$3 WHERE id=$1", rid, b.action, a["discord_id"])
    await db.audit(a["discord_id"], "report_close", str(rid), {"action": b.action}); return {"ok": True}

@router.get("/audit")
async def audit(a=Depends(require_admin)):
    return [ser(r) for r in await db.pool.fetch("SELECT * FROM audit_log ORDER BY id DESC LIMIT 200")]


@router.post("/rescan")
async def rescan_all(a=Depends(require_admin)):
    from ..bot import bot, refresh_guild
    n = 0
    for g in list(bot.guilds): await refresh_guild(g); n += 1
    await db.audit(a["discord_id"], "rescan_all", None, {"servers": n}); return {"scanned": n}
