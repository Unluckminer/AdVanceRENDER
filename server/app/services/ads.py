from datetime import datetime, timedelta, timezone
from .. import database as db
from ..config import PLANS, MIN_MEMBERS, PER_GUILD_PER_DAY, REACH_HARD_CAP_FACTOR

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
        if source == "auto" and ad["status"] != "active": raise PushError("paused", "AutoPublish benötigt eine aktive Anzeige. Die Planung wurde gestoppt.")
        g = await c.fetchrow("SELECT * FROM guilds WHERE guild_id=$1", ad["guild_id"]) if ad["guild_id"] else None
        if not g or not g["enabled"] or g["banned"] or not g["bot_present"]:
            raise PushError("guild_not_eligible", f"Ursprungsserver erfuellt die Voraussetzungen nicht (/ad-adchannel, /ad-adminrole, mindestens {MIN_MEMBERS} Mitglieder).")
        plan = PLANS[user["plan"]]
        features = plan["features"]
        if len(ad["images"] or []) > plan["max_images"]:
            raise PushError("plan_images_limit", f"Dein aktueller Plan erlaubt maximal {plan['max_images']} Bild(er) pro Anzeige. Bearbeite die Anzeige vor der Veröffentlichung.")
        if ad["text_size"] != "normal" and "text_size" not in features:
            raise PushError("plan_feature_text_size", "Die Textgrößen-Anpassung ist in deinem aktuellen Plan nicht enthalten.")
        layout = ad["layout"] or {}
        default_layout = {"desc_style": "normal", "headline_position": "top", "accent_color": "#5865F2", "bold_words": ""}
        if layout and layout != default_layout and "creative_studio" not in features:
            raise PushError("plan_feature_creative_studio", "Die Creative-Studio-Gestaltung ist in deinem aktuellen Plan nicht enthalten.")
        if ad["button_color"] != "blurple" and "creative_studio" not in features:
            raise PushError("plan_feature_creative_studio", "CTA-Farben sind in deinem aktuellen Plan nicht enthalten.")
        max_reach = max(1, int((g["member_count"] or 0) * plan["reach_mult"]))
        if ad["requested_reach"] and ad["requested_reach"] > max_reach:
            raise PushError("reach_exceeds_plan_limit", f"Dein aktueller Plan erlaubt für diesen Server maximal {max_reach:,} Mitglieder Reichweite. Bearbeite das Ziel vor der Veröffentlichung.")
        target = min(int(ad["requested_reach"] or max_reach), max_reach)
        if REACH_HARD_CAP_FACTOR:
            target = min(target, int((g["member_count"] or 0) * REACH_HARD_CAP_FACTOR))
        candidates = await c.fetch(
            """SELECT g.guild_id,g.member_count FROM guilds g
               WHERE g.enabled AND NOT g.banned AND g.bot_present AND g.member_count >= $4 AND g.guild_id<>$1
                 AND NOT EXISTS (SELECT 1 FROM publications x WHERE x.target_guild_id=g.guild_id AND x.ad_id=$2 AND x.created_at>now()-interval '12 hours')
                 AND (SELECT count(*) FROM publications x WHERE x.target_guild_id=g.guild_id AND x.status='sent' AND x.created_at>now()-interval '1 day')<$3
               ORDER BY random() LIMIT 200""",
            g["guild_id"], ad["id"], PER_GUILD_PER_DAY, MIN_MEMBERS,
        )
        capacity = sum(int(r["member_count"] or 0) for r in candidates)
        if capacity < target:
            raise PushError("network_capacity", f"Aktuell stehen etwa {capacity:,} erreichbare Mitglieder in {len(candidates)} passenden Partner-Servern zur Verfügung; dein Ziel sind {target:,}. Bitte wähle ein kleineres Ziel oder versuche es später erneut.")
        candidate_ids = [int(r["guild_id"]) for r in candidates]
        last = await c.fetchval("SELECT max(created_at) FROM push_log WHERE user_id=$1", user_id)
        if last:
            wait = (last + timedelta(minutes=plan["cooldown_min"]) - datetime.now(timezone.utc)).total_seconds()
            if wait > 0: raise PushError("cooldown", f"Cooldown aktiv: noch {int(wait // 60) + 1} Min.", int(wait) + 1)
        if plan["daily_ads"] is not None:
            used = await c.fetchval("SELECT count(*) FROM push_log WHERE user_id=$1 AND created_at>=date_trunc('day', now() AT TIME ZONE 'utc') AT TIME ZONE 'utc'", user_id)
            if used >= plan["daily_ads"]: raise PushError("daily_limit", f"Tageslimit erreicht ({plan['daily_ads']}).")
        push_id = await c.fetchval("INSERT INTO push_log(user_id,ad_id,source) VALUES($1,$2,$3) RETURNING id", user_id, ad_id, source)
        await c.execute("UPDATE ads SET status='active', last_pushed_at=now() WHERE id=$1", ad_id)
        await c.execute("INSERT INTO jobs(kind,payload) VALUES('distribute',$1)", {"ad_id": ad_id, "push_id": push_id, "candidate_ids": candidate_ids})
    return {"push_id": push_id}

async def cooldown_remaining(user_id: int, plan_key: str) -> int:
    last = await db.pool.fetchval("SELECT max(created_at) FROM push_log WHERE user_id=$1", user_id)
    if not last: return 0
    return max(0, int((last + timedelta(minutes=PLANS[plan_key]["cooldown_min"]) - datetime.now(timezone.utc)).total_seconds()))
