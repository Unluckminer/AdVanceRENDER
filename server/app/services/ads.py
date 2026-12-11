from datetime import datetime, timedelta, timezone
from .. import database as db
from ..config import PLANS

class PushError(Exception):
    def __init__(self, code, msg, retry_after=None):
        super().__init__(msg); self.code, self.msg, self.retry_after = code, msg, retry_after

async def enqueue_push(user_id: int, ad_id: int, source="manual") -> dict:
    """Einzige Stelle, die Plan-, Cooldown- und Tageslimit prueft. Genutzt von API, Bot und AutoPublish."""
    async with db.pool.acquire() as c, c.transaction():
        user = await c.fetchrow("SELECT * FROM users WHERE discord_id=$1 FOR UPDATE", user_id)  # serialisiert doppelte Requests
        if not user or user["banned"]: raise PushError("forbidden", "Account nicht verfuegbar.")
        ad = await c.fetchrow("SELECT * FROM ads WHERE id=$1 AND owner_id=$2 AND status<>'removed'", ad_id, user_id)
        if not ad: raise PushError("not_found", "Anzeige nicht gefunden.")
        if ad["is_private"]: raise PushError("private", "Private Anzeigen koennen nicht ins Netzwerk veroeffentlicht werden.")
        if source == "auto" and ad["status"] == "paused": raise PushError("paused", "Anzeige pausiert.")
        g = await c.fetchrow("SELECT * FROM guilds WHERE guild_id=$1", ad["guild_id"]) if ad["guild_id"] else None
        if not g or not g["enabled"] or g["banned"] or not g["bot_present"]:
            raise PushError("guild_not_eligible", "Ursprungsserver erfuellt die Voraussetzungen nicht (/ad-adchannel, /ad-adminrole, 51+ Mitglieder).")
        plan = PLANS[user["plan"]]
        last = await c.fetchval("SELECT max(created_at) FROM push_log WHERE user_id=$1", user_id)
        if last:
            wait = (last + timedelta(minutes=plan["cooldown_min"]) - datetime.now(timezone.utc)).total_seconds()
            if wait > 0: raise PushError("cooldown", f"Cooldown aktiv: noch {int(wait // 60) + 1} Min.", int(wait) + 1)
        if plan["daily_ads"] is not None:
            used = await c.fetchval("SELECT count(*) FROM push_log WHERE user_id=$1 AND created_at>=date_trunc('day', now() AT TIME ZONE 'utc') AT TIME ZONE 'utc'", user_id)
            if used >= plan["daily_ads"]: raise PushError("daily_limit", f"Tageslimit erreicht ({plan['daily_ads']}).")
        push_id = await c.fetchval("INSERT INTO push_log(user_id,ad_id,source) VALUES($1,$2,$3) RETURNING id", user_id, ad_id, source)
        await c.execute("UPDATE ads SET status='active', last_pushed_at=now() WHERE id=$1", ad_id)
        await c.execute("INSERT INTO jobs(kind,payload) VALUES('distribute',$1)", {"ad_id": ad_id, "push_id": push_id})
    return {"push_id": push_id}

async def cooldown_remaining(user_id: int, plan_key: str) -> int:
    last = await db.pool.fetchval("SELECT max(created_at) FROM push_log WHERE user_id=$1", user_id)
    if not last: return 0
    return max(0, int((last + timedelta(minutes=PLANS[plan_key]["cooldown_min"]) - datetime.now(timezone.utc)).total_seconds()))
