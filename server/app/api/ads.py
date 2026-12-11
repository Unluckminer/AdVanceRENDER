from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from .. import database as db
from ..config import PLANS, MAX_HEADLINE, MAX_DESCRIPTION
from ..security import current_user
from ..services import ads as svc
from ..utils import ser
from . import media

router = APIRouter(prefix="/api/ads")

class AdIn(BaseModel):
    guild_id: int | None = None
    headline: str = Field(min_length=1, max_length=MAX_HEADLINE)
    description: str = Field(default="", max_length=MAX_DESCRIPTION)
    badge: str | None = Field(default=None, max_length=24)
    images: list[str] = []
    button_label: str | None = Field(default=None, max_length=32)
    button_url: str | None = Field(default=None, max_length=300)
    button_color: Literal["blurple", "green", "red", "grey"] = "blurple"
    text_size: Literal["small", "normal", "large"] = "normal"
    layout: dict | None = None
    is_private: bool = False
    @field_validator("images")
    @classmethod
    def https_imgs(cls, v):
        if any(not (isinstance(x, str) and x.startswith("https://") and len(x) <= 500) for x in v): raise ValueError("Bild-URLs muessen mit https:// beginnen")
        return v
    @field_validator("layout")
    @classmethod
    def clean_layout(cls, v):
        if not v: return None
        ok = {"desc_style": {"normal", "bold", "quote"}, "headline_position": {"top", "bottom"}}
        return {k: x for k, x in v.items() if k in ok and x in ok[k]} or None
    @field_validator("button_url")
    @classmethod
    def https_btn(cls, v):
        if v and not v.startswith("https://"): raise ValueError("Button-Link muss https:// sein")
        return v or None

async def validate(user, b: AdIn, c):
    plan = PLANS[user["plan"]]
    if len(b.images) > plan["max_images"]: raise HTTPException(403, f"plan_images_limit:{plan['max_images']}")
    if b.text_size != "normal" and "text_size" not in plan["features"]: raise HTTPException(403, "plan_feature_text_size")
    if b.layout and "creative_studio" not in plan["features"]: raise HTTPException(403, "plan_feature_creative_studio")
    if bool(b.button_label) != bool(b.button_url): raise HTTPException(422, "button_needs_label_and_url")
    if b.is_private:
        if "private_ads" not in plan["features"]: raise HTTPException(403, "plan_feature_private_ads")
        b.guild_id = None
    else:
        if not b.guild_id: raise HTTPException(422, "guild_required")
        ok = await c.fetchval("SELECT 1 FROM user_guilds ug JOIN guilds g USING (guild_id) WHERE ug.user_id=$1 AND ug.guild_id=$2 AND ug.can_manage AND g.bot_present", user["discord_id"], b.guild_id)
        if not ok: raise HTTPException(403, "guild_not_manageable")

COLS = "guild_id,headline,description,badge,images,button_label,button_url,button_color,text_size,layout,is_private"
def vals(b: AdIn): return [b.guild_id, b.headline, b.description, b.badge, b.images, b.button_label, b.button_url, b.button_color, b.text_size, b.layout, b.is_private]

@router.get("")
async def list_ads(private: bool | None = None, u=Depends(current_user)):
    rows = await db.pool.fetch("""SELECT a.*, COALESCE(p.cnt,0)::int AS publications, COALESCE(p.reach,0)::int AS estimated_reach, COALESCE(p.servers,0)::int AS servers, (SELECT count(*) FROM ad_clicks k WHERE k.ad_id=a.id)::int AS clicks
        FROM ads a LEFT JOIN (SELECT ad_id, count(*) FILTER (WHERE status='sent') cnt, sum(reach) FILTER (WHERE status='sent') reach,
                              count(DISTINCT target_guild_id) FILTER (WHERE status='sent') servers FROM publications GROUP BY ad_id) p ON p.ad_id=a.id
        WHERE a.owner_id=$1 AND a.status<>'removed' AND ($2::bool IS NULL OR a.is_private=$2) ORDER BY a.created_at DESC""", u["discord_id"], private)
    return [ser(r) for r in rows]

@router.post("")
async def create(b: AdIn, u=Depends(current_user)):
    async with db.pool.acquire() as c, c.transaction():
        await validate(u, b, c)
        r = await c.fetchrow(f"INSERT INTO ads(owner_id,{COLS}) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12) RETURNING *", u["discord_id"], *vals(b))
    return ser(r)

@router.put("/{ad_id}")
async def update(ad_id: int, b: AdIn, u=Depends(current_user)):
    async with db.pool.acquire() as c, c.transaction():
        old = await c.fetchrow("SELECT images FROM ads WHERE id=$1 AND owner_id=$2 AND status<>'removed'", ad_id, u["discord_id"])
        if not old: raise HTTPException(404, "not_found")
        await validate(u, b, c)
        r = await c.fetchrow(f"UPDATE ads SET ({COLS})=($3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13) WHERE id=$1 AND owner_id=$2 RETURNING *", ad_id, u["discord_id"], *vals(b))
    await media.cleanup(u["discord_id"], [x for x in old["images"] if x not in b.images])
    return ser(r)

@router.delete("/{ad_id}")
async def delete(ad_id: int, u=Depends(current_user)):
    row = await db.pool.fetchrow("DELETE FROM ads WHERE id=$1 AND owner_id=$2 RETURNING images", ad_id, u["discord_id"])
    if not row: raise HTTPException(404, "not_found")
    await media.cleanup(u["discord_id"], row["images"])
    return {"ok": True}

async def _set_status(ad_id, uid, status):
    r = await db.pool.execute("UPDATE ads SET status=$3 WHERE id=$1 AND owner_id=$2 AND status<>'removed' AND NOT (is_private AND $3='active')", ad_id, uid, status)
    if r == "UPDATE 0": raise HTTPException(404, "not_found")
    return {"ok": True}

@router.post("/{ad_id}/pause")
async def pause(ad_id: int, u=Depends(current_user)): return await _set_status(ad_id, u["discord_id"], "paused")

@router.post("/{ad_id}/resume")
async def resume(ad_id: int, u=Depends(current_user)): return await _set_status(ad_id, u["discord_id"], "active")

@router.post("/{ad_id}/publish")
async def publish(ad_id: int, u=Depends(current_user)):
    try: return await svc.enqueue_push(u["discord_id"], ad_id, "manual")
    except svc.PushError as e: raise HTTPException(429 if e.code in ("cooldown", "daily_limit") else 400, {"code": e.code, "message": e.msg, "retry_after": e.retry_after})

@router.post("/{ad_id}/duplicate")
async def duplicate(ad_id: int, u=Depends(current_user)):
    r = await db.pool.fetchrow(f"INSERT INTO ads(owner_id,{COLS}) SELECT owner_id,{COLS} FROM ads WHERE id=$1 AND owner_id=$2 AND status<>'removed' RETURNING *", ad_id, u["discord_id"])
    if not r: raise HTTPException(404, "not_found")
    return ser(r)
