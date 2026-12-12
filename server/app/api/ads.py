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
    requested_reach: int | None = Field(default=None, ge=1, le=2147483647)
    headline: str = Field(min_length=1, max_length=MAX_HEADLINE)
    description: str = Field(default="", max_length=MAX_DESCRIPTION)
    badge: str | None = Field(default=None, max_length=24)
    images: list[str] = Field(default_factory=list)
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
        out = {}
        if v.get("desc_style") in {"normal", "bold", "quote"}: out["desc_style"] = v["desc_style"]
        if v.get("headline_position") in {"top", "bottom"}: out["headline_position"] = v["headline_position"]
        accent = v.get("accent_color")
        if isinstance(accent, str) and __import__("re").fullmatch(r"#[0-9A-Fa-f]{6}", accent): out["accent_color"] = accent.upper()
        bold_words = v.get("bold_words")
        if isinstance(bold_words, str): out["bold_words"] = bold_words[:200]
        return out or None
    @field_validator("button_url")
    @classmethod
    def https_btn(cls, v):
        if v and not v.startswith("https://"): raise ValueError("Button-Link muss https:// sein")
        return v or None

async def validate(user, b: AdIn, c):
    plan = PLANS[user["plan"]]
    if len(b.images) > plan["max_images"]: raise HTTPException(403, f"plan_images_limit:{plan['max_images']}")
    if b.images:
        urls = list(dict.fromkeys(b.images))
        owned = await c.fetchval("SELECT count(DISTINCT url) FROM media WHERE owner_id=$1 AND url=ANY($2::text[])", user["discord_id"], urls)
        if int(owned or 0) != len(urls): raise HTTPException(422, "images_not_owned")
    if b.text_size != "normal" and "text_size" not in plan["features"]: raise HTTPException(403, "plan_feature_text_size")
    default_layout = {"desc_style": "normal", "headline_position": "top", "accent_color": "#5865F2", "bold_words": ""}
    if b.layout and b.layout != default_layout and "creative_studio" not in plan["features"]: raise HTTPException(403, "plan_feature_creative_studio")
    if b.layout == default_layout and "creative_studio" not in plan["features"]: b.layout = None
    if b.button_color != "blurple" and "creative_studio" not in plan["features"]: raise HTTPException(403, "plan_feature_creative_studio")
    if bool(b.button_label) != bool(b.button_url): raise HTTPException(422, "button_needs_label_and_url")
    if b.is_private:
        if "private_ads" not in plan["features"]: raise HTTPException(403, "plan_feature_private_ads")
        b.guild_id = None
    else:
        if not b.guild_id: raise HTTPException(422, "guild_required")
        ok = await c.fetchval("SELECT 1 FROM user_guilds ug JOIN guilds g USING (guild_id) WHERE ug.user_id=$1 AND ug.guild_id=$2 AND ug.can_manage AND g.bot_present", user["discord_id"], b.guild_id)
        if not ok: raise HTTPException(403, "guild_not_manageable")
        origin = await c.fetchrow("SELECT member_count,enabled,banned FROM guilds WHERE guild_id=$1", b.guild_id)
        if not origin or not origin["enabled"] or origin["banned"]:
            raise HTTPException(422, "guild_not_ready")
        max_reach = max(1, int(origin["member_count"] * plan["reach_mult"]))
        if b.requested_reach is None: b.requested_reach = max_reach
        if b.requested_reach > max_reach:
            raise HTTPException(422, f"reach_exceeds_plan_limit:{max_reach}")

COLS = "guild_id,requested_reach,headline,description,badge,images,button_label,button_url,button_color,text_size,layout,is_private"
def vals(b: AdIn): return [b.guild_id, b.requested_reach, b.headline, b.description, b.badge, b.images, b.button_label, b.button_url, b.button_color, b.text_size, b.layout, b.is_private]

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
        r = await c.fetchrow(f"INSERT INTO ads(owner_id,{COLS}) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13) RETURNING *", u["discord_id"], *vals(b))
    return ser(r)

@router.put("/{ad_id}")
async def update(ad_id: int, b: AdIn, u=Depends(current_user)):
    async with db.pool.acquire() as c, c.transaction():
        old = await c.fetchrow("SELECT images FROM ads WHERE id=$1 AND owner_id=$2 AND status<>'removed'", ad_id, u["discord_id"])
        if not old: raise HTTPException(404, "not_found")
        await validate(u, b, c)
        r = await c.fetchrow(f"UPDATE ads SET ({COLS})=($3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14) WHERE id=$1 AND owner_id=$2 RETURNING *", ad_id, u["discord_id"], *vals(b))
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
async def pause(ad_id: int, u=Depends(current_user)):
    result = await _set_status(ad_id, u["discord_id"], "paused")
    await db.pool.execute("UPDATE autopublish SET active=false,last_error='Ad paused' WHERE ad_id=$1 AND user_id=$2", ad_id, u["discord_id"])
    return result

@router.post("/{ad_id}/resume")
async def resume(ad_id: int, u=Depends(current_user)):
    async with db.pool.acquire() as c, c.transaction():
        row = await c.fetchrow("SELECT * FROM ads WHERE id=$1 AND owner_id=$2 AND status<>'removed'", ad_id, u["discord_id"])
        if not row: raise HTTPException(404, "not_found")
        body = AdIn(
            guild_id=row["guild_id"], requested_reach=row["requested_reach"], headline=row["headline"],
            description=row["description"], badge=row["badge"], images=row["images"],
            button_label=row["button_label"], button_url=row["button_url"], button_color=row["button_color"],
            text_size=row["text_size"], layout=row["layout"], is_private=row["is_private"],
        )
        await validate(u, body, c)
        if body.is_private: raise HTTPException(404, "not_found")
        await c.execute("UPDATE ads SET status='active' WHERE id=$1 AND owner_id=$2", ad_id, u["discord_id"])
    return {"ok": True}

@router.post("/{ad_id}/publish")
async def publish(ad_id: int, u=Depends(current_user)):
    try: return await svc.enqueue_push(u["discord_id"], ad_id, "manual")
    except svc.PushError as e: raise HTTPException(429 if e.code in ("cooldown", "daily_limit") else 400, {"code": e.code, "message": e.msg, "retry_after": e.retry_after})

@router.post("/{ad_id}/duplicate")
async def duplicate(ad_id: int, u=Depends(current_user)):
    async with db.pool.acquire() as c, c.transaction():
        old = await c.fetchrow("SELECT * FROM ads WHERE id=$1 AND owner_id=$2 AND status<>'removed'", ad_id, u["discord_id"])
        if not old: raise HTTPException(404, "not_found")
        body = AdIn(
            guild_id=old["guild_id"], requested_reach=old["requested_reach"], headline=old["headline"],
            description=old["description"], badge=old["badge"], images=old["images"],
            button_label=old["button_label"], button_url=old["button_url"], button_color=old["button_color"],
            text_size=old["text_size"], layout=old["layout"], is_private=old["is_private"],
        )
        await validate(u, body, c)
        r = await c.fetchrow(f"INSERT INTO ads(owner_id,{COLS}) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13) RETURNING *", u["discord_id"], *vals(body))
    return ser(r)
