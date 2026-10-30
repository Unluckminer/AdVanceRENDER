from __future__ import annotations

import hashlib
import io
import os
import asyncio
import hmac
import json
import re
import secrets
import time
from datetime import datetime,timedelta,timezone
from calendar import monthrange
from pathlib import Path
from urllib.parse import urlparse, quote

import discord
import httpx
from fastapi import FastAPI,HTTPException,Request,UploadFile,File,Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse,RedirectResponse,Response,FileResponse
from pydantic import BaseModel,Field

from . import db
from .bot import bot
from .config import (
    API_BASE_URL,DISCORD_CLIENT_ID,DIAMOND_PRICE_CENTS,DIAMOND_MAX_REACH_MULTIPLIER,MAX_PRICE_CENTS,MAX_MAX_REACH_MULTIPLIER,
    FREE_MAX_REACH_MULTIPLIER,GOLD_MAX_REACH_MULTIPLIER,GOLD_PRICE_CENTS,MIN_MEMBERS,
    PRIVATE_AD_BASE_CENTS,PRIVATE_AD_PER_100_CENTS,STRIPE_CURRENCY,STRIPE_SECRET_KEY,
    STRIPE_WEBHOOK_SECRET,WEB_BASE_URL,BOT_INVITE_URL,
    OAUTH_REDIRECT_URI,WISPBYTE_RELAY_SECRET,TURNSTILE_SECRET_KEY,TURNSTILE_ALLOWED_HOSTNAMES,ADMIN_DISCORD_IDS,
    STRIPE_GOLD_PRICE_ID,STRIPE_DIAMOND_PRICE_ID,STRIPE_MAX_PRICE_ID,STRIPE_BILLING_PORTAL_CONFIGURATION_ID,STRIPE_PLAN_PRICE_IDS,
)

# Defensive local definition: the frontend mounting decision must never depend
# on an import-time NameError if configuration changes between deployments.
SERVE_FRONTEND = os.getenv("SERVE_FRONTEND", "0").strip().lower() in {"1", "true", "yes", "on"}
from .discord_api import current_user,current_user_guilds,exchange_code,oauth_url
from .services import configure_admin_role,configure_channel,create_campaign,get_user_plan,is_ad_admin,is_eligible_guild,is_valid_http_url,is_valid_invite,private_ad_price_cents,start_campaign,stop_campaign,republish_campaign,choose_private_source_guild,private_network_capacity,upsert_guild,channel_readiness,normalize_creative_layout,get_manual_publish_status
from .media import cleanup_campaign_media, delete_uploaded_assets, redact_private_order_payload, uploaded_filenames

APP_VERSION = "2026.10.30.3-media-retention-and-ad-purge"
app=FastAPI(title="AdVance API",version=APP_VERSION)
def _select_upload_dir() -> Path:
    candidates = []
    configured = os.getenv("UPLOAD_DIR", "").strip()
    if configured:
        candidates.append(Path(configured))
    candidates.extend([Path("/var/data/advance-uploads"), Path("data/uploads"), Path("/tmp/advance-uploads")])
    last_error = None
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write-test"
            probe.write_bytes(b"ok")
            probe.unlink(missing_ok=True)
            return candidate
        except OSError as exc:
            last_error = exc
            continue
    raise RuntimeError(f"No writable upload directory is available: {last_error}")

UPLOAD_DIR = _select_upload_dir()
app.add_middleware(CORSMiddleware,allow_origins=[WEB_BASE_URL],allow_credentials=True,allow_methods=["*"],allow_headers=["*"])
COOKIE="advance_session"
# Rolling session lifetime. The server extends active sessions; persistent Postgres
# is required on ephemeral hosts so a deploy/restart does not erase the session rows.
try:
    SESSION_TTL_DAYS = max(7, min(90, int(os.getenv("SESSION_TTL_DAYS", "30"))))
except ValueError:
    SESSION_TTL_DAYS = 30

ADMIN_BROADCAST_TASKS: dict[int, asyncio.Task] = {}

def configured_admin_ids() -> set[str]:
    return {part.strip() for part in (ADMIN_DISCORD_IDS or os.getenv("ADMIN_DISCORD_IDS", "")).split(",") if part.strip().isdigit()}

async def require_admin(request: Request):
    user = await session_user(request)
    if not user:
        raise HTTPException(401, "Sign in with your authorized Discord admin account to continue.")
    if str(user.get("discord_user_id")) not in configured_admin_ids():
        raise HTTPException(403, "Admin access is not enabled for this Discord account. Add your Discord user ID to ADMIN_DISCORD_IDS in Render.")
    return user

class ChannelBody(BaseModel): channel_id:str
class RoleBody(BaseModel): role_id:str
class CampaignAction(BaseModel): campaign_id:int
class CampaignCreateWeb(BaseModel):
    guild_id:str
    badge:str|None=None
    title:str
    description:str
    image_url:str|None=None
    image_urls:list[str]=Field(default_factory=list)
    accent_color:str|None=None
    button_color:str|None=None
    cta_label:str|None=None
    cta_url:str|None=None
    visit_server_url:str|None=None
    add_friend_url:str|None=None
    ad_layout:str|None=None
    text_scale:float=Field(default=1.0, ge=0.9, le=1.2)
    bold_words:list[str]=Field(default_factory=list)
    italic_words:list[str]=Field(default_factory=list)
    creative_layout:dict=Field(default_factory=dict)
    auto_publish:bool=False
    requested_reach:int=Field(gt=0)
class UpgradeCreate(BaseModel): plan:str
class CheckoutConfirmBody(BaseModel): session_id:str=Field(min_length=10,max_length=255)
class AdminSuspendBody(BaseModel):
    reason:str=Field(default="Violation of AdVance rules.", min_length=3, max_length=500)
    duration:str=Field(default="lifetime", min_length=1, max_length=16)
class AdminSubscriptionGrantBody(BaseModel):
    plan:str=Field(min_length=1, max_length=16)
    duration:str=Field(default="1m", min_length=1, max_length=16)
class AdminReportReviewBody(BaseModel): status:str=Field(min_length=1, max_length=20)
class AdminBroadcastBody(BaseModel):
    title:str=Field(min_length=2,max_length=100)
    description:str=Field(min_length=1,max_length=1600)
    media_filename:str|None=None
    cta_label:str|None=Field(default=None,max_length=24)
    cta_url:str|None=Field(default=None,max_length=500)
class TurnstileVerifyBody(BaseModel): token:str=Field(min_length=1,max_length=2048); action:str="dashboard_access"
class PrivateAdCreate(BaseModel):
    requested_reach:int=Field(gt=0)
    badge:str|None=None
    title:str=Field(min_length=1,max_length=80)
    description:str=Field(min_length=1,max_length=1000)
    image_url:str|None=None
    image_urls:list[str]=Field(default_factory=list)
    accent_color:str|None=None
    button_color:str|None=None
    cta_label:str|None=None
    cta_url:str|None=None
    visit_server_url:str|None=None
    add_friend_url:str|None=None
    auto_publish:bool=False
    ad_layout:str|None=None
    text_scale:float=Field(default=1.0, ge=0.9, le=1.2)
    bold_words:list[str]=Field(default_factory=list)
    italic_words:list[str]=Field(default_factory=list)
    creative_layout:dict=Field(default_factory=dict)
    server_invite_url:str|None=None


def parse_iso(value):
    try: return datetime.fromisoformat(value)
    except Exception: return None


def _utc_datetime(value):
    parsed = parse_iso(value) if isinstance(value, str) else value
    if not parsed:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _expiry_for_duration(duration: str) -> str | None:
    """Resolve moderation/grant durations using UTC calendar time."""
    duration = str(duration or "").strip().lower()
    now = datetime.now(timezone.utc)
    if duration == "lifetime":
        return None
    if duration == "1h":
        end = now + timedelta(hours=1)
    elif duration == "24h":
        end = now + timedelta(hours=24)
    elif duration == "1m":
        month_index = now.month  # one calendar month after the current month
        year = now.year + (month_index // 12)
        month = (month_index % 12) + 1
        end = now.replace(year=year, month=month, day=min(now.day, monthrange(year, month)[1]))
    elif duration == "1y":
        try:
            end = now.replace(year=now.year + 1)
        except ValueError:  # February 29 -> February 28
            end = now.replace(year=now.year + 1, day=28)
    else:
        raise HTTPException(400, "Choose a valid duration: 1h, 24h, 1m, 1y or lifetime.")
    return end.isoformat()


async def active_user_suspension(user_id: str):
    row = await db.execute("SELECT * FROM user_bans WHERE discord_user_id=? AND active=1", (str(user_id),), fetch=True)
    if not row:
        return None
    expires = _utc_datetime(row.get("expires_at"))
    if expires and expires <= datetime.now(timezone.utc):
        await db.execute("UPDATE user_bans SET active=0,updated_at=? WHERE discord_user_id=?", (db.now_iso(), str(user_id)))
        return None
    return row


def set_auth(response, token):
    response.set_cookie(
        COOKIE, token, httponly=True, secure=API_BASE_URL.startswith("https://"),
        samesite="none" if API_BASE_URL.startswith("https://") else "lax",
        max_age=SESSION_TTL_DAYS * 24 * 3600, path="/",
    )

async def session_user(request:Request):
    # Prefer the persistent localStorage bearer token sent by the frontend, but
    # gracefully fall back to the HTTP-only cookie if one token is stale.
    auth=request.headers.get("Authorization","")
    bearer=auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    cookie=request.cookies.get(COOKIE) or ""
    tokens=list(dict.fromkeys(token for token in (bearer, cookie) if token))
    if not tokens: return None
    now=datetime.now(timezone.utc)
    for token in tokens:
        row=await db.execute("SELECT * FROM sessions WHERE token=?",(token,),fetch=True)
        if not row:
            continue
        expires=parse_iso(row["expires_at"])
        if expires and expires.tzinfo is None:
            expires=expires.replace(tzinfo=timezone.utc)
        if not expires or expires < now:
            await db.execute("DELETE FROM sessions WHERE token=?",(token,))
            continue
        # Sliding 30-day expiry: active users stay signed in; inactive sessions
        # eventually expire. Extend at most once per day to avoid a DB write on
        # every API request.
        target_expiry=now+timedelta(days=SESSION_TTL_DAYS)
        if expires < now+timedelta(days=max(1,SESSION_TTL_DAYS-1)):
            value=target_expiry.isoformat()
            await db.execute("UPDATE sessions SET expires_at=? WHERE token=?",(value,token))
            row["expires_at"]=value
        return row
    return None

async def user_or_401(request):
    user=await session_user(request)
    if not user: raise HTTPException(401,"Not authenticated")
    suspension = await active_user_suspension(str(user["discord_user_id"]))
    if suspension:
        reason = (suspension.get("reason") or "AdVance account suspended.").strip()
        until = suspension.get("expires_at")
        expiry_text = f" until {until}" if until else " indefinitely"
        raise HTTPException(403, f"Your AdVance account is suspended{expiry_text}. Reason: {reason}. Contact AdVance support if you believe this is a mistake.")
    return user

async def allowed_guild_ids(user):
    try: return set(json.loads(user.get("guild_ids") or "[]"))
    except Exception: return set()

@app.on_event("startup")
async def startup():
    await db.init_db()
    print(f"[AdVance] Stripe secret key configured: {bool(STRIPE_SECRET_KEY)}")
    print(f"[AdVance] Stripe webhook secret configured: {bool(STRIPE_WEBHOOK_SECRET)}")
    print(f"[AdVance] Login sessions use a rolling {SESSION_TTL_DAYS}-day lifetime.")
    if not db.DATABASE_URL:
        print("[AdVance] WARNING: SUPABASE_DB_URL is not set. Sessions are stored in local SQLite; on an ephemeral host, a deploy/restart can reset login sessions. Configure the Supabase Session Pooler URL to keep sessions, subscriptions and cooldowns persistent.")

@app.get("/", include_in_schema=False)
async def root():
    # The API host is not the dashboard host; send browser visits to the configured website.
    return RedirectResponse(WEB_BASE_URL, status_code=307)


@app.head("/", include_in_schema=False)
async def root_head():
    # Some host probes use HEAD / instead of the configured /health route.
    # Return 200 so a harmless probe does not see 405 and trigger restarts.
    return Response(status_code=200)


@app.get("/health")
async def health():
    bot_user_id = str(bot.user.id) if bot.user else None
    configured_client_id = str(DISCORD_CLIENT_ID) if DISCORD_CLIENT_ID else None
    from .config import get_discord_token
    return {
        "ok": True,
        "token_configured": bool(get_discord_token()),
        "bot_ready": bot.is_ready(),
        "bot_name": "AdVance",
        "bot_user_id": bot_user_id,
        "configured_client_id": configured_client_id,
        "client_id_matches_bot": bool(bot_user_id and configured_client_id and bot_user_id == configured_client_id),
        "turnstile_configured": bool(TURNSTILE_SECRET_KEY),
        "website": WEB_BASE_URL,
        "oauth_redirect_uri": OAUTH_REDIRECT_URI,
        "version": APP_VERSION,
        "session_ttl_days": SESSION_TTL_DAYS,
        "persistent_database_configured": bool(db.DATABASE_URL),
    }

@app.post("/api/turnstile/verify")
async def verify_turnstile(body: TurnstileVerifyBody):
    """Validate the one-time Turnstile token on the server before opening the dashboard."""
    if not TURNSTILE_SECRET_KEY:
        raise HTTPException(503, "Cloudflare Turnstile is not configured on the server.")
    token = body.token.strip()
    if not token:
        raise HTTPException(400, "Cloudflare verification token is missing.")
    if body.action != "dashboard_access":
        raise HTTPException(400, "Cloudflare verification action is invalid.")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=4.0)) as client:
            response = await client.post(
                "https://challenges.cloudflare.com/turnstile/v0/siteverify",
                data={"secret": TURNSTILE_SECRET_KEY, "response": token},
            )
            response.raise_for_status()
            result = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        print(f"[AdVance] Turnstile Siteverify request failed: {type(exc).__name__}")
        raise HTTPException(502, "Cloudflare verification is temporarily unavailable.") from exc

    if not result.get("success"):
        # Do not log or return the user's token or the private secret.
        raise HTTPException(400, "Cloudflare verification failed. Please return to the landing page and try again.")
    expected_action = "dashboard_access"
    if result.get("action") != expected_action:
        raise HTTPException(400, "Cloudflare verification action did not match.")

    configured_hosts = [host.strip().lower().rstrip(".") for host in TURNSTILE_ALLOWED_HOSTNAMES.split(",") if host.strip()]
    if not configured_hosts:
        configured_host = (urlparse(WEB_BASE_URL).hostname or "").lower().rstrip(".")
        configured_hosts = [configured_host] if configured_host else []
    response_host = str(result.get("hostname") or "").lower().rstrip(".")
    if configured_hosts and response_host not in configured_hosts:
        print(f"[AdVance] Turnstile hostname mismatch: received={response_host!r}")
        raise HTTPException(400, "Cloudflare verification came from an unapproved website hostname.")
    return {"ok": True, "action": expected_action}


@app.get("/api/public/config")
async def public_config():
    return {
        "name":"AdVance","min_members":MIN_MEMBERS,
        "plans":[
            {"id":"free","name":"Free","price_cents":0,"range":f"{FREE_MAX_REACH_MULTIPLIER:g}×","max_multiplier":FREE_MAX_REACH_MULTIPLIER,"private_ads":0,"cooldown_minutes":180,"max_images":1,"daily_push_limit":3,"features":["Fair Trades",f"{FREE_MAX_REACH_MULTIPLIER:g}× reach","Manual push every 3 hours","1 image","Standard embed","Standard buttons","No automated push","No free Private Ads"]},
            {"id":"gold","name":"Gold","price_cents":GOLD_PRICE_CENTS,"range":f"{GOLD_MAX_REACH_MULTIPLIER:g}×","max_multiplier":GOLD_MAX_REACH_MULTIPLIER,"private_ads":2,"cooldown_minutes":120,"max_images":2,"daily_push_limit":10,"features":[f"{GOLD_MAX_REACH_MULTIPLIER:g}× reach","Manual push every 2 hours","2 images","Custom badge and accent color","Bold keywords + text size 90–120%","No free positioning editor","Standard buttons","No automated push","2 free Private Ads"]},
            {"id":"diamond","name":"Diamond","price_cents":DIAMOND_PRICE_CENTS,"range":f"{DIAMOND_MAX_REACH_MULTIPLIER:g}×","max_multiplier":DIAMOND_MAX_REACH_MULTIPLIER,"private_ads":5,"cooldown_minutes":90,"max_images":5,"daily_push_limit":20,"features":[f"{DIAMOND_MAX_REACH_MULTIPLIER:g}× reach","Manual push every 1.5 hours","5 images","All Gold creative features","Dedicated poster editor: drag, resize, reposition and hide/show elements","Per-element font sizing in the poster editor","Up to 5 clickable gallery images","No automated push","5 free Private Ads"]},
            {"id":"max","name":"MAX","price_cents":MAX_PRICE_CENTS,"range":f"{MAX_MAX_REACH_MULTIPLIER:g}×","max_multiplier":MAX_MAX_REACH_MULTIPLIER,"private_ads":5,"cooldown_minutes":60,"max_images":5,"daily_push_limit":30,"features":[f"{MAX_MAX_REACH_MULTIPLIER:g}× reach","Manual push every hour","5 images","All Diamond creative controls through the poster editor","Individual target URLs for each button","Fully automatic republish every 3 hours","5 free Private Ads"]},
        ],
        "private_pricing":{"base_cents":PRIVATE_AD_BASE_CENTS,"per_100_cents":PRIVATE_AD_PER_100_CENTS,"currency":STRIPE_CURRENCY},
        "website_url":WEB_BASE_URL,
        "bot_invite_url":BOT_INVITE_URL,
        "oauth_redirect_uri":OAUTH_REDIRECT_URI,
    }

@app.get("/auth/login")
async def login(next: str = "/"):
    # Only allow known same-site destinations to avoid OAuth open redirects.
    redirect_after = next if next in {"/", "/admin.html"} else "/"
    if not DISCORD_CLIENT_ID:
        raise HTTPException(503, "Discord OAuth is not configured: DISCORD_CLIENT_ID is missing.")
    if not os.getenv("DISCORD_CLIENT_SECRET", ""):
        raise HTTPException(503, "Discord OAuth is not configured: DISCORD_CLIENT_SECRET is missing.")
    if bot.user and str(bot.user.id) != str(DISCORD_CLIENT_ID):
        raise HTTPException(503, f"Discord configuration does not match the running bot. CLIENT_ID={DISCORD_CLIENT_ID}, BOT_ID={bot.user.id}. Beide müssen zur selben Discord Application gehören.")
    state=secrets.token_urlsafe(32)
    await db.execute("INSERT INTO oauth_states(state,created_at,redirect_after) VALUES (?,?,?)",(state,db.now_iso(),redirect_after))
    return RedirectResponse(oauth_url(state))

@app.get("/auth/callback")
async def auth_callback(code:str|None=None,state:str|None=None,error:str|None=None):
    fail=f"{WEB_BASE_URL}/?error="
    if error:
        from urllib.parse import quote
        description = error
        return RedirectResponse(fail + quote(description))
    if not code or not state: return RedirectResponse(fail+"missing_oauth_data")
    row=await db.execute("SELECT * FROM oauth_states WHERE state=?",(state,),fetch=True)
    if not row: return RedirectResponse(fail+"invalid_state")
    redirect_after = row.get("redirect_after") or "/"
    await db.execute("DELETE FROM oauth_states WHERE state=?",(state,))
    try:
        token=await exchange_code(code); user=await current_user(token["access_token"]); guilds=await current_user_guilds(token["access_token"])
    except Exception:
        return RedirectResponse(fail+"discord_api_error")
    # Persist only the Discord account details explicitly requested for registration.
    await db.execute("INSERT INTO registered_users(discord_user_id,email,email_verified,username,created_at,updated_at) VALUES (?,?,?,?,?,?) ON CONFLICT(discord_user_id) DO UPDATE SET email=excluded.email,email_verified=excluded.email_verified,username=excluded.username,updated_at=excluded.updated_at", (user["id"], user.get("email"), int(bool(user.get("verified"))), user.get("global_name") or user.get("username") or "Discord User", db.now_iso(), db.now_iso()))
    suspension = await active_user_suspension(str(user["id"]))
    if suspension:
        from urllib.parse import urlencode
        reason = (suspension.get("reason") or "Violation of AdVance rules.").strip()[:500]
        details = {"error": "account_suspended", "reason": reason}
        if suspension.get("expires_at"):
            details["until"] = suspension["expires_at"]
        return RedirectResponse(f"{WEB_BASE_URL}/?{urlencode(details)}", status_code=303)
    managed=[g["id"] for g in guilds if g.get("owner") or (int(g.get("permissions",0)) & 0x20) or (int(g.get("permissions",0)) & 0x8)]
    session_token=secrets.token_urlsafe(48)
    expires=datetime.now(timezone.utc)+timedelta(days=SESSION_TTL_DAYS)
    await db.execute("INSERT INTO sessions(token,discord_user_id,username,avatar,expires_at,guild_ids,created_at) VALUES (?,?,?,?,?,?,?)",(session_token,user["id"],user.get("global_name") or user.get("username") or "Discord User",user.get("avatar"),expires.isoformat(),json.dumps(managed),db.now_iso()))
    ticket=secrets.token_urlsafe(32); ticket_exp=datetime.now(timezone.utc)+timedelta(minutes=2)
    await db.execute("INSERT INTO login_tickets(ticket,session_token,expires_at,created_at) VALUES (?,?,?,?)",(ticket,session_token,ticket_exp.isoformat(),db.now_iso()))
    destination = f"{WEB_BASE_URL}/admin.html?ticket={ticket}" if redirect_after == "/admin.html" else f"{WEB_BASE_URL}/?ticket={ticket}"
    return RedirectResponse(destination,status_code=303)

@app.post("/auth/exchange")
async def auth_exchange(body:dict):
    ticket=(body.get("ticket") or "").strip()
    row=await db.execute("SELECT * FROM login_tickets WHERE ticket=?",(ticket,),fetch=True)
    if not row: raise HTTPException(400,"Login ticket is invalid or already used.")
    expires=parse_iso(row["expires_at"])
    await db.execute("DELETE FROM login_tickets WHERE ticket=?",(ticket,))
    if not expires or expires<datetime.now(timezone.utc): raise HTTPException(400,"Login ticket expired.")
    response=JSONResponse({"token":row["session_token"]}); set_auth(response,row["session_token"]); return response

@app.post("/auth/logout")
async def logout(request:Request):
    auth=request.headers.get("Authorization","")
    bearer=auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    cookie=request.cookies.get(COOKIE) or ""
    for token in dict.fromkeys(token for token in (bearer,cookie) if token):
        await db.execute("DELETE FROM sessions WHERE token=?",(token,))
    response=JSONResponse({"ok":True}); response.delete_cookie(COOKIE); return response

@app.get("/api/me")
async def api_me(request:Request):
    user=await user_or_401(request); plan=await get_user_plan(user["discord_user_id"])
    sub=await db.execute("SELECT * FROM subscriptions WHERE discord_user_id=?",(user["discord_user_id"],),fetch=True)
    return {"id":user["discord_user_id"],"username":user["username"],"avatar":user["avatar"],"plan":plan,"subscription":sub}

# ---------------------------- Admin control plane ----------------------------

@app.get("/api/admin/me")
async def api_admin_me(request: Request):
    user = await require_admin(request)
    return {"id": str(user["discord_user_id"]), "username": user.get("username") or "Discord admin", "is_admin": True}

@app.get("/api/admin/overview")
async def api_admin_overview(request: Request):
    await require_admin(request)
    users = await db.execute(
        "SELECT COUNT(*) AS n FROM (SELECT discord_user_id FROM registered_users UNION SELECT discord_user_id FROM sessions UNION SELECT discord_user_id FROM subscriptions UNION SELECT creator_user_id AS discord_user_id FROM campaigns WHERE creator_user_id IS NOT NULL) AS all_users",
        fetch=True,
    )
    suspension_rows = await db.execute("SELECT discord_user_id,expires_at FROM user_bans WHERE active=1", fetchall=True)
    suspended_count = 0
    now_utc = datetime.now(timezone.utc)
    for suspension_row in suspension_rows or []:
        expiry = _utc_datetime(suspension_row.get("expires_at"))
        if expiry and expiry <= now_utc:
            await db.execute("UPDATE user_bans SET active=0,updated_at=? WHERE discord_user_id=?", (db.now_iso(), suspension_row["discord_user_id"]))
        else:
            suspended_count += 1
    servers = await db.execute("SELECT COUNT(*) AS n FROM guilds WHERE enabled=1 AND banned=0 AND ad_channel_id IS NOT NULL AND member_count>=?", (MIN_MEMBERS,), fetch=True)
    campaigns = await db.execute("SELECT COUNT(*) AS n FROM campaigns", fetch=True)
    recent = await db.execute("SELECT id,title,status,target_count,success_count,failure_count,created_at FROM admin_broadcasts ORDER BY id DESC LIMIT 5", fetchall=True)
    configured = await db.execute("SELECT id,ad_channel_id,enabled,banned,member_count FROM guilds WHERE enabled=1 AND banned=0 AND ad_channel_id IS NOT NULL", fetchall=True)
    reachable_members = 0
    online_ids = set()
    eligible_live = 0
    presence_enabled = bool(getattr(getattr(bot, "intents", None), "presences", False) and getattr(getattr(bot, "intents", None), "members", False))
    for record in configured or []:
        try: live = bot.get_guild(int(record["id"]))
        except (ValueError, TypeError): live = None
        if not live or not is_eligible_guild(live): continue
        try: channel = live.get_channel(int(record["ad_channel_id"]))
        except (TypeError, ValueError): channel = None
        if not isinstance(channel, discord.TextChannel) or not channel_readiness(live, channel).get("ready"):
            continue
        eligible_live += 1
        reachable_members += max(0, int(live.member_count or record.get("member_count") or 0))
        if presence_enabled:
            for member in live.members:
                if not getattr(member, "bot", False) and str(getattr(getattr(member, "status", None), "name", "offline")) != "offline":
                    online_ids.add(str(member.id))
    return {
        "users": int((users or {}).get("n", 0)),
        "suspended_users": suspended_count,
        "eligible_servers": int(eligible_live),
        "campaigns": int((campaigns or {}).get("n", 0)),
        "bot_ready": bool(bot.is_ready()),
        "bot_guild_count": len(bot.guilds),
        "network_reachable_members": reachable_members,
        "online_members": len(online_ids) if presence_enabled else None,
        "presence_enabled": presence_enabled,
        "presence_reason": None if presence_enabled else "Enable Server Members and Presence intents in the Discord Developer Portal and set DISCORD_ENABLE_MEMBERS_INTENT=1 and DISCORD_ENABLE_PRESENCE_INTENT=1 in Render.",
        "recent_broadcasts": recent or [],
    }

@app.get("/api/admin/users")
async def api_admin_users(request: Request, q: str = "", limit: int = 200, offset: int = 0):
    await require_admin(request)
    q = q.strip()[:100]
    limit = max(1, min(500, int(limit)))
    offset = max(0, int(offset))
    query = """
      WITH all_user_ids AS (
        SELECT discord_user_id FROM registered_users
        UNION SELECT discord_user_id FROM sessions
        UNION SELECT discord_user_id FROM subscriptions
        UNION SELECT creator_user_id AS discord_user_id FROM campaigns WHERE creator_user_id IS NOT NULL
      )
      SELECT ids.discord_user_id,
             COALESCE(u.username, (SELECT s.username FROM sessions s WHERE s.discord_user_id=ids.discord_user_id ORDER BY s.created_at DESC LIMIT 1), ids.discord_user_id) AS username,
             COALESCE(u.email, '') AS email,
             COALESCE(sub.plan, 'free') AS plan,
             COALESCE(sub.status, 'inactive') AS subscription_status,
             COALESCE(sub.grant_source, 'stripe') AS subscription_source,
             sub.current_period_end AS subscription_expires_at,
             (SELECT COUNT(*) FROM campaigns c WHERE c.creator_user_id=ids.discord_user_id) AS campaign_count,
             (SELECT COUNT(*) FROM private_orders po WHERE po.discord_user_id=ids.discord_user_id) AS private_order_count,
             COALESCE(b.active, 0) AS suspension_active,
             COALESCE(b.reason, '') AS suspension_reason,
             b.expires_at AS suspended_until,
             COALESCE(u.created_at, (SELECT s.created_at FROM sessions s WHERE s.discord_user_id=ids.discord_user_id ORDER BY s.created_at ASC LIMIT 1), '') AS created_at
      FROM all_user_ids ids
      LEFT JOIN registered_users u ON u.discord_user_id=ids.discord_user_id
      LEFT JOIN subscriptions sub ON sub.discord_user_id=ids.discord_user_id
      LEFT JOIN user_bans b ON b.discord_user_id=ids.discord_user_id
      WHERE (? = '' OR LOWER(ids.discord_user_id) LIKE LOWER(?) OR LOWER(COALESCE(u.username,'')) LIKE LOWER(?) OR LOWER(COALESCE(u.email,'')) LIKE LOWER(?))
      ORDER BY created_at DESC
      LIMIT ? OFFSET ?
    """
    term = f"%{q}%"
    rows = await db.execute(query, (q, term, term, term, limit, offset), fetchall=True)
    now_utc = datetime.now(timezone.utc)
    for row in rows or []:
        suspended = bool(row.get("suspension_active"))
        expiry = _utc_datetime(row.get("suspended_until"))
        if suspended and expiry and expiry <= now_utc:
            await db.execute("UPDATE user_bans SET active=0,updated_at=? WHERE discord_user_id=?", (db.now_iso(), str(row["discord_user_id"])))
            suspended = False
        row["suspended"] = suspended
        row["suspension_active"] = int(suspended)
    count_rows = await db.execute(
        """WITH all_user_ids AS (
          SELECT discord_user_id FROM registered_users UNION SELECT discord_user_id FROM sessions
          UNION SELECT discord_user_id FROM subscriptions UNION SELECT creator_user_id AS discord_user_id FROM campaigns WHERE creator_user_id IS NOT NULL
        ) SELECT COUNT(*) AS n FROM all_user_ids ids
          LEFT JOIN registered_users u ON u.discord_user_id=ids.discord_user_id
          WHERE (?='' OR LOWER(ids.discord_user_id) LIKE LOWER(?) OR LOWER(COALESCE(u.username,'')) LIKE LOWER(?) OR LOWER(COALESCE(u.email,'')) LIKE LOWER(?))""",
        (q, term, term, term), fetch=True,
    )
    return {"users": rows or [], "total": int((count_rows or {}).get("n", 0)), "limit": limit, "offset": offset}

@app.post("/api/admin/users/{discord_user_id}/suspend")
async def api_admin_suspend_user(discord_user_id: str, body: AdminSuspendBody, request: Request):
    admin = await require_admin(request)
    user_id = str(discord_user_id).strip()
    if not re.fullmatch(r"\d{15,22}", user_id):
        raise HTTPException(400, "Enter a valid Discord user ID.")
    if user_id in configured_admin_ids():
        raise HTTPException(400, "A configured admin cannot be suspended from this dashboard.")
    if body.duration not in {"1h", "24h", "1m", "1y", "lifetime"}:
        raise HTTPException(400, "Choose 1h, 24h, 1m, 1y or lifetime.")
    registered = await db.execute("SELECT username FROM registered_users WHERE discord_user_id=?", (user_id,), fetch=True)
    session = await db.execute("SELECT username FROM sessions WHERE discord_user_id=? ORDER BY created_at DESC LIMIT 1", (user_id,), fetch=True)
    username = (registered or session or {}).get("username") or user_id
    reason = body.reason.strip() or "Violation of AdVance rules."
    expires_at = _expiry_for_duration(body.duration)
    now = db.now_iso()
    await db.execute(
        """INSERT INTO user_bans(discord_user_id,username,reason,banned_by,banned_at,updated_at,active,expires_at)
           VALUES (?,?,?,?,?,?,1,?)
           ON CONFLICT(discord_user_id) DO UPDATE SET username=excluded.username,reason=excluded.reason,banned_by=excluded.banned_by,banned_at=excluded.banned_at,updated_at=excluded.updated_at,active=1,expires_at=excluded.expires_at""",
        (user_id, username, reason, str(admin["discord_user_id"]), now, now, expires_at),
    )
    # Existing sessions are invalidated immediately; the callback blocks fresh sign-ins until expiry.
    await db.execute("DELETE FROM sessions WHERE discord_user_id=?", (user_id,))
    active_campaigns = await db.execute("SELECT id,guild_id FROM campaigns WHERE creator_user_id=? AND status='active'", (user_id,), fetchall=True)
    for campaign in active_campaigns or []:
        try:
            await stop_campaign(bot, int(campaign["id"]), str(campaign["guild_id"]))
        except Exception as exc:
            print(f"[AdVance Admin] Could not fully remove campaign #{campaign.get('id')} during suspension: {type(exc).__name__}")
        await db.execute("UPDATE campaigns SET status='stopped',auto_publish=0,stopped_at=? WHERE id=? AND status='active'", (now, campaign["id"]))
    await db.execute("UPDATE campaigns SET auto_publish=0 WHERE creator_user_id=?", (user_id,))
    return {"ok": True, "discord_user_id": user_id, "username": username, "suspended": True, "reason": reason, "expires_at": expires_at, "duration": body.duration, "stopped_campaigns": len(active_campaigns or [])}


@app.post("/api/admin/users/{discord_user_id}/unsuspend")
async def api_admin_unsuspend_user(discord_user_id: str, request: Request):
    await require_admin(request)
    user_id = str(discord_user_id).strip()
    if not re.fullmatch(r"\d{15,22}", user_id):
        raise HTTPException(400, "Enter a valid Discord user ID.")
    await db.execute("UPDATE user_bans SET active=0,updated_at=? WHERE discord_user_id=?", (db.now_iso(), user_id))
    return {"ok": True, "discord_user_id": user_id, "suspended": False}


@app.post("/api/admin/users/{discord_user_id}/subscription")
async def api_admin_grant_subscription(discord_user_id: str, body: AdminSubscriptionGrantBody, request: Request):
    admin = await require_admin(request)
    user_id = str(discord_user_id).strip()
    if not re.fullmatch(r"\d{15,22}", user_id):
        raise HTTPException(400, "Enter a valid Discord user ID.")
    plan = body.plan.strip().lower()
    if plan not in {"gold", "diamond", "max"}:
        raise HTTPException(400, "Choose Gold, Diamond or MAX.")
    if body.duration not in {"1m", "1y", "lifetime"}:
        raise HTTPException(400, "Choose 1m, 1y or lifetime for a manual subscription.")
    known = await db.execute(
        """SELECT discord_user_id FROM registered_users WHERE discord_user_id=?
           UNION SELECT discord_user_id FROM sessions WHERE discord_user_id=?
           UNION SELECT discord_user_id FROM subscriptions WHERE discord_user_id=?
           UNION SELECT creator_user_id AS discord_user_id FROM campaigns WHERE creator_user_id=?
           LIMIT 1""", (user_id, user_id, user_id, user_id), fetch=True)
    if not known:
        raise HTTPException(404, "This Discord account is not registered in AdVance yet.")
    expiry = _expiry_for_duration(body.duration)
    allowance = 2 if plan == "gold" else 5
    now = db.now_iso()
    await db.execute(
        """INSERT INTO subscriptions(discord_user_id,plan,status,stripe_customer_id,stripe_subscription_id,current_period_end,grant_source,private_ads_allowance,private_ads_used,updated_at)
           VALUES (?,?, 'active',NULL,NULL,?,'admin',?,0,?)
           ON CONFLICT(discord_user_id) DO UPDATE SET plan=excluded.plan,status='active',current_period_end=excluded.current_period_end,grant_source='admin',private_ads_allowance=excluded.private_ads_allowance,private_ads_used=0,updated_at=excluded.updated_at""",
        (user_id, plan, expiry, allowance, now),
    )
    await db.execute("UPDATE campaigns SET plan=? WHERE creator_user_id=?", (plan, user_id))
    return {"ok": True, "discord_user_id": user_id, "plan": plan, "status": "active", "grant_source": "admin", "expires_at": expiry, "private_ads_allowance": allowance}


@app.get("/api/admin/reports")
async def api_admin_reports(request: Request, status: str = "open", limit: int = 100, offset: int = 0):
    await require_admin(request)
    status = (status or "open").lower().strip()
    if status not in {"open", "reviewed", "dismissed", "all"}:
        raise HTTPException(400, "Choose open, reviewed, dismissed or all reports.")
    limit = max(1, min(250, int(limit)))
    offset = max(0, int(offset))
    rows = await db.execute(
        """SELECT r.id AS report_id, r.placement_id, r.reporter_id,
                  COALESCE(reporter.username, (SELECT s.username FROM sessions s WHERE s.discord_user_id=r.reporter_id ORDER BY s.created_at DESC LIMIT 1), r.reporter_id) AS reporter_name,
                  r.reason, r.created_at AS reported_at, r.status AS report_status,
                  r.reviewed_by, r.reviewed_at,
                  c.id AS campaign_id, c.title AS ad_title, c.description AS ad_description,
                  c.kind AS ad_kind, c.plan AS ad_plan, c.status AS campaign_status,
                  c.creator_user_id, COALESCE(creator.username, c.creator_user_id, 'Unknown') AS creator_name,
                  c.invite_url AS destination_url, c.image_url, c.image_urls,
                  c.created_at AS ad_created_at, p.message_id, p.target_guild_id,
                  COALESCE(target.name, p.target_guild_id) AS target_server_name,
                  p.target_channel_id, p.target_channel_name, p.posted_at, p.removed_at,
                  COALESCE(source.name, p.source_guild_id) AS source_server_name
           FROM reports r
           JOIN placements p ON p.id=r.placement_id
           JOIN campaigns c ON c.id=p.campaign_id
           LEFT JOIN registered_users reporter ON reporter.discord_user_id=r.reporter_id
           LEFT JOIN registered_users creator ON creator.discord_user_id=c.creator_user_id
           LEFT JOIN guilds target ON target.id=p.target_guild_id
           LEFT JOIN guilds source ON source.id=p.source_guild_id
           WHERE (?='all' OR r.status=?)
           ORDER BY CASE WHEN r.status='open' THEN 0 WHEN r.status='reviewed' THEN 1 ELSE 2 END, r.created_at DESC
           LIMIT ? OFFSET ?""",
        (status, status, limit, offset), fetchall=True,
    )
    counts = await db.execute("SELECT status, COUNT(*) AS n FROM reports GROUP BY status", fetchall=True)
    return {"reports": rows or [], "counts": {str(item.get("status") or "open"): int(item.get("n") or 0) for item in (counts or [])}, "status": status, "limit": limit, "offset": offset}


@app.post("/api/admin/reports/{report_id}/review")
async def api_admin_review_report(report_id: int, body: AdminReportReviewBody, request: Request):
    admin = await require_admin(request)
    status = body.status.lower().strip()
    if status not in {"reviewed", "dismissed"}:
        raise HTTPException(400, "Report status must be reviewed or dismissed.")
    exists = await db.execute("SELECT id FROM reports WHERE id=?", (int(report_id),), fetch=True)
    if not exists:
        raise HTTPException(404, "Report not found.")
    await db.execute(
        "UPDATE reports SET status=?, reviewed_by=?, reviewed_at=? WHERE id=?",
        (status, str(admin["discord_user_id"]), db.now_iso(), int(report_id)),
    )
    return {"ok": True, "report_id": int(report_id), "status": status}


@app.get("/api/admin/servers")
async def api_admin_servers(request: Request):
    await require_admin(request)
    rows = await db.execute(
        "SELECT id,name,member_count,ad_channel_id,ad_channel_name,enabled,banned,updated_at FROM guilds ORDER BY enabled DESC,member_count DESC,name ASC LIMIT 1000",
        fetchall=True,
    )
    result = []
    for row in rows or []:
        live = bot.get_guild(int(row["id"])) if str(row.get("id", "")).isdigit() else None
        eligible = False
        reason = None
        if row.get("banned"):
            reason = "Server excluded by AdVance administration."
        elif not row.get("enabled") or not row.get("ad_channel_id"):
            reason = "Server has not enabled and configured an AdVance ad channel."
        elif live is None:
            reason = "AdVance bot is not connected to this server."
        elif not is_eligible_guild(live):
            reason = f"Server does not meet the current {MIN_MEMBERS}-member minimum."
        else:
            channel_id = str(row.get("ad_channel_id") or "")
            channel = live.get_channel(int(channel_id)) if channel_id.isdigit() else None
            if channel is None and channel_id.isdigit():
                try:
                    channel = await live.fetch_channel(int(channel_id))
                except Exception:
                    channel = None
            if not isinstance(channel, discord.TextChannel):
                reason = "The configured ad channel is missing or is not a text channel."
            else:
                readiness = channel_readiness(live, channel)
                eligible = bool(readiness.get("ready"))
                if not eligible:
                    reason = "; ".join(readiness.get("problems") or readiness.get("missing_bot_permissions") or ["Channel permission check failed."])
        result.append({**row, "bot_connected": bool(live), "eligible": eligible, "eligibility_reason": reason})
    return {"servers": result}

ADMIN_MEDIA_TYPES = {
    "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif",
    "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov",
}

@app.post("/api/admin/media")
async def api_admin_media_upload(request: Request, upload: UploadFile = File(...)):
    admin = await require_admin(request)
    mime = (upload.content_type or "").lower().split(";")[0].strip()
    ext = ADMIN_MEDIA_TYPES.get(mime)
    if not ext:
        raise HTTPException(400, "Upload a PNG, JPG, WEBP, GIF, MP4, WEBM or MOV file.")
    data = await upload.read(24 * 1024 * 1024 + 1)
    if not data:
        raise HTTPException(400, "The selected file is empty.")
    if len(data) > 24 * 1024 * 1024:
        raise HTTPException(413, "Media files must be 24 MB or smaller to fit the standard Discord upload limit.")
    original = Path(upload.filename or f"admin-media{ext}").name.replace("\x00", "").replace("\\", "_").replace("\r", "").replace("\n", "")[:120]
    # Trust the validated MIME mapping for the attachment extension, not a user-provided path/name.
    original_stem = Path(original).stem[:96].strip() or "admin-media"
    original = f"{original_stem}{ext}"
    filename = f"{secrets.token_hex(16)}{ext}"
    await db.execute(
        "INSERT INTO admin_media_uploads(filename,original_name,content_type,content,size_bytes,uploaded_by,created_at) VALUES (?,?,?,?,?,?,?)",
        (filename, original, mime, data, len(data), str(admin["discord_user_id"]), db.now_iso()),
    )
    return {"filename": filename, "original_name": original, "content_type": mime, "size_bytes": len(data)}

@app.get("/api/admin/broadcasts")
async def api_admin_broadcasts(request: Request):
    await require_admin(request)
    rows = await db.execute(
        "SELECT id,title,description,media_filename,cta_label,cta_url,author_id,status,target_count,success_count,failure_count,created_at,started_at,finished_at FROM admin_broadcasts ORDER BY id DESC LIMIT 50",
        fetchall=True,
    )
    return {"broadcasts": rows or []}

@app.post("/api/admin/broadcasts", status_code=202)
async def api_admin_create_broadcast(body: AdminBroadcastBody, request: Request):
    admin = await require_admin(request)
    if not bot.is_ready():
        raise HTTPException(503, "The AdVance bot is not connected to Discord yet. No message was sent.")
    title = body.title.strip()
    description = body.description.strip()
    if len(title) < 2 or not description:
        raise HTTPException(400, "Add a headline and message before publishing.")
    media_filename = (body.media_filename or "").strip() or None
    if media_filename:
        if not re.fullmatch(r"[a-f0-9]{32}\.(?:png|jpg|webp|gif|mp4|webm|mov)", media_filename):
            raise HTTPException(400, "The selected media upload is invalid. Upload the file again.")
        media = await db.execute("SELECT filename FROM admin_media_uploads WHERE filename=?", (media_filename,), fetch=True)
        if not media:
            raise HTTPException(400, "The selected media file was not found. Upload it again.")
    cta_label = (body.cta_label or "").strip()[:24] or None
    cta_url = (body.cta_url or "").strip() or None
    if cta_url and not is_valid_http_url(cta_url):
        raise HTTPException(400, "The CTA link must start with http:// or https://.")
    if bool(cta_label) != bool(cta_url):
        raise HTTPException(400, "Provide both a button label and a button link, or leave both empty.")
    configured_targets = await db.execute(
        "SELECT id,ad_channel_id FROM guilds WHERE enabled=1 AND banned=0 AND ad_channel_id IS NOT NULL AND member_count>=?",
        (MIN_MEMBERS,), fetchall=True,
    )
    live_ready_targets = 0
    for candidate in configured_targets or []:
        gid = str(candidate.get("id") or "")
        guild = bot.get_guild(int(gid)) if gid.isdigit() else None
        if not guild or not is_eligible_guild(guild):
            continue
        cid = str(candidate.get("ad_channel_id") or "")
        channel = guild.get_channel(int(cid)) if cid.isdigit() else None
        if isinstance(channel, discord.TextChannel) and channel_readiness(guild, channel).get("ready"):
            live_ready_targets += 1
    if not live_ready_targets:
        raise HTTPException(409, "No eligible servers are ready for a global broadcast. No message was sent. Check that the bot is online and that at least one opted-in server has a public ad channel with the required permissions.")
    broadcast_id = await db.execute(
        "INSERT INTO admin_broadcasts(title,description,media_filename,cta_label,cta_url,author_id,status,created_at) VALUES (?,?,?,?,?,?,?,?)",
        (title, description, media_filename, cta_label, cta_url, str(admin["discord_user_id"]), "queued", db.now_iso()),
    )
    task = asyncio.create_task(_deliver_admin_broadcast(int(broadcast_id)))
    ADMIN_BROADCAST_TASKS[int(broadcast_id)] = task
    task.add_done_callback(lambda _: ADMIN_BROADCAST_TASKS.pop(int(broadcast_id), None))
    return {"ok": True, "broadcast_id": int(broadcast_id), "status": "queued", "message": "The broadcast was queued for eligible, opted-in AdVance servers."}

async def _deliver_admin_broadcast(broadcast_id: int) -> None:
    row = await db.execute("SELECT * FROM admin_broadcasts WHERE id=?", (broadcast_id,), fetch=True)
    if not row:
        return
    if not bot.is_ready():
        await db.execute("UPDATE admin_broadcasts SET status='failed',finished_at=? WHERE id=?", (db.now_iso(), broadcast_id))
        return
    media = None
    if row.get("media_filename"):
        media = await db.execute("SELECT filename,original_name,content_type,content FROM admin_media_uploads WHERE filename=?", (row["media_filename"],), fetch=True)
        if not media:
            await db.execute("UPDATE admin_broadcasts SET status='failed',finished_at=? WHERE id=?", (db.now_iso(), broadcast_id))
            return
    targets = await db.execute(
        "SELECT * FROM guilds WHERE enabled=1 AND banned=0 AND ad_channel_id IS NOT NULL AND member_count>=? ORDER BY member_count DESC",
        (MIN_MEMBERS,), fetchall=True,
    )
    target_count = len(targets or [])
    await db.execute("UPDATE admin_broadcasts SET status='sending',started_at=?,target_count=? WHERE id=?", (db.now_iso(), target_count, broadcast_id))
    success_count = 0
    failure_count = 0
    for target in targets or []:
        guild_id = str(target.get("id") or "")
        guild_name = str(target.get("name") or guild_id)
        channel_id = str(target.get("ad_channel_id") or "") or None
        message_id = None
        status = "failed"
        safe_error = None
        delivered_at = None
        try:
            guild = bot.get_guild(int(guild_id)) if guild_id.isdigit() else None
            if guild is None:
                raise RuntimeError("AdVance bot is not connected to this server.")
            if not is_eligible_guild(guild):
                raise RuntimeError(f"Server does not meet the current {MIN_MEMBERS}-member minimum.")
            channel = guild.get_channel(int(channel_id)) if channel_id and channel_id.isdigit() else None
            if channel is None and channel_id and channel_id.isdigit():
                try:
                    channel = await guild.fetch_channel(int(channel_id))
                except Exception:
                    channel = None
            if not isinstance(channel, discord.TextChannel):
                raise RuntimeError("The configured public ad channel is missing or is not a text channel.")
            readiness = channel_readiness(guild, channel)
            if not readiness.get("ready"):
                missing = readiness.get("missing_bot_permissions") or []
                raise RuntimeError("Ad channel is not ready" + (f"; missing permissions: {', '.join(missing)}" if missing else "."))
            content = f"**{row['title']}**\n{row['description']}"[:2000]
            view = None
            if row.get("cta_url") and row.get("cta_label"):
                view = discord.ui.View(timeout=None)
                view.add_item(discord.ui.Button(label=str(row["cta_label"])[:24], style=discord.ButtonStyle.link, url=row["cta_url"]))
            send_kwargs = {"content": content, "allowed_mentions": discord.AllowedMentions.none()}
            if view is not None:
                send_kwargs["view"] = view
            if media:
                send_kwargs["file"] = discord.File(io.BytesIO(bytes(media["content"])), filename=media["original_name"])
            sent = await channel.send(**send_kwargs)
            message_id = str(sent.id)
            status = "sent"
            delivered_at = db.now_iso()
            success_count += 1
        except discord.Forbidden:
            safe_error = "AdVance is missing permission to view or send messages in this server's configured ad channel."
            failure_count += 1
        except discord.HTTPException as exc:
            if getattr(exc, "status", None) == 429:
                safe_error = "Discord is temporarily rate-limiting outgoing messages (HTTP 429). Try a later broadcast."
            else:
                safe_error = f"Discord rejected this delivery (HTTP {getattr(exc, 'status', 'unknown')}). Check bot permissions and channel settings."
            failure_count += 1
        except Exception as exc:
            safe_error = str(exc)[:500] or "Delivery was skipped because the server is not eligible."
            failure_count += 1
        await db.execute(
            """INSERT INTO admin_broadcast_deliveries(broadcast_id,guild_id,guild_name,channel_id,message_id,status,error,delivered_at)
               VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(broadcast_id,guild_id) DO UPDATE SET guild_name=excluded.guild_name,channel_id=excluded.channel_id,message_id=excluded.message_id,status=excluded.status,error=excluded.error,delivered_at=excluded.delivered_at""",
            (broadcast_id, guild_id, guild_name, channel_id, message_id, status, safe_error, delivered_at),
        )
    final_status = "sent" if success_count and not failure_count else "partial" if success_count else "failed"
    await db.execute(
        "UPDATE admin_broadcasts SET status=?,success_count=?,failure_count=?,finished_at=? WHERE id=?",
        (final_status, success_count, failure_count, db.now_iso(), broadcast_id),
    )

@app.get("/api/admin/broadcasts/{broadcast_id}/deliveries")
async def api_admin_broadcast_deliveries(broadcast_id: int, request: Request):
    await require_admin(request)
    rows = await db.execute("SELECT guild_id,guild_name,channel_id,message_id,status,error,delivered_at FROM admin_broadcast_deliveries WHERE broadcast_id=? ORDER BY guild_name ASC", (broadcast_id,), fetchall=True)
    return {"deliveries": rows or []}

# -------------------------- End admin control plane --------------------------


@app.post("/api/uploads")
async def api_uploads(request:Request, files:list[UploadFile]=File(...), purpose: str = Form(default="network-ad"), auto_publish: bool = Form(default=False)):
    user = await user_or_401(request)
    # New normal-ad uploads are also subject to the account-wide publishing
    # cooldown, rather than allowing the UI/API to upload repeatedly and only
    # rejecting at final publish. Private Ads have their own paid checkout path.
    current_plan = await get_user_plan(str(user["discord_user_id"]))
    if purpose != "private-ad":
        status = await get_manual_publish_status(str(user["discord_user_id"]), current_plan)
        if not status["allowed"]:
            raise HTTPException(429, status["message"], headers={"Retry-After": str(max(1, status.get("remaining_seconds", 0)))})
    if purpose not in {"network-ad", "private-ad"}:
        raise HTTPException(400, "Unknown upload purpose.")
    if auto_publish and current_plan != "max":
        raise HTTPException(403, "AutoPublish and persistent source images are exclusive to MAX.")
    if not files or len(files)>5:
        raise HTTPException(400,"Upload between 1 and 5 images.")
    allowed={"image/png":".png","image/jpeg":".jpg","image/webp":".webp","image/gif":".gif"}
    results=[]; total=0
    for upload in files:
        mime=(upload.content_type or "").lower()
        if mime not in allowed:
            raise HTTPException(400,"Only PNG, JPG, WEBP or GIF images are supported.")
        data=await upload.read()
        if len(data)>8_000_000:
            raise HTTPException(413,"Each image must be 8 MB or smaller.")
        total += len(data)
        if total>25_000_000:
            raise HTTPException(413,"The total upload size must stay under 25 MB.")
        name=f"{secrets.token_hex(16)}{allowed[mime]}"
        # Ordinary ads use a short-lived local upload only. Discord receives its
        # own attachment copy at publish time, so AdVance need not retain a BLOB.
        # Private checkout is asynchronous and therefore gets a 24-hour temporary
        # database copy. MAX AutoPublish gets a temporary DB copy promoted to
        # permanent only after its first successful publication.
        persist_temporarily = purpose == "private-ad"
        persist_for_auto = purpose == "network-ad" and auto_publish and current_plan == "max"
        if db.DATABASE_URL and (persist_temporarily or persist_for_auto):
            from datetime import timedelta
            reason = "private_checkout" if persist_temporarily else "max_autopublish_pending"
            expiry = (datetime.now(timezone.utc) + timedelta(days=7) if persist_temporarily else datetime.now(timezone.utc) + timedelta(hours=48)).isoformat()
            await db.execute(
                "INSERT INTO uploaded_images(filename,content_type,content,created_at,retention_reason,expires_at) VALUES (?,?,?,?,?,?) ON CONFLICT(filename) DO UPDATE SET content_type=excluded.content_type,content=excluded.content,retention_reason=excluded.retention_reason,expires_at=excluded.expires_at",
                (name, mime, data, db.now_iso(), reason, expiry),
            )
        else:
            (UPLOAD_DIR/name).write_bytes(data)
        results.append(f"{API_BASE_URL}/uploads/{name}")
    return {"images":results}


@app.get("/uploads/{filename}")
async def serve_uploaded_image(filename: str):
    # Use a restrictive filename check; upload-generated names are hex + extension.
    if not re.fullmatch(r"[a-f0-9]{32}\.(?:png|jpg|webp|gif)", filename):
        raise HTTPException(404, "Image not found.")
    if db.DATABASE_URL:
        row = await db.execute("SELECT content_type,content FROM uploaded_images WHERE filename=?", (filename,), fetch=True)
        if row:
            return Response(content=bytes(row["content"]), media_type=row["content_type"], headers={"Cache-Control":"public, max-age=31536000, immutable"})
    # Fall back to the temporary local upload path for ordinary (non-auto) ads.
    path = UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(404, "Image not found.")
    return FileResponse(path, media_type={"png":"image/png","jpg":"image/jpeg","webp":"image/webp","gif":"image/gif"}.get(path.suffix.lstrip("."),"application/octet-stream"), headers={"Cache-Control":"public, max-age=31536000, immutable"})


@app.get("/api/servers")
async def api_servers(request:Request):
    user=await user_or_401(request); allowed=await allowed_guild_ids(user); result=[]
    for gid in allowed:
        row=await db.execute("SELECT * FROM guilds WHERE id=?",(gid,),fetch=True); live=bot.get_guild(int(gid))
        if live:
            # Keep the dashboard aligned with the live Discord state instead of
            # relying on the bot's periodic background refresh.
            await upsert_guild(live)
            row=await db.execute("SELECT * FROM guilds WHERE id=?",(gid,),fetch=True)
        members=live.member_count if live else (row["member_count"] if row else 0)
        channel=live.get_channel(int(row["ad_channel_id"])) if live and row and row.get("ad_channel_id") else None
        from .services import channel_readiness
        readiness=channel_readiness(live,channel) if live else {"ready":False,"publicly_visible":False,"missing_bot_permissions":[],"problems":["AdVance is not installed."]}
        result.append({
            "id":gid,"name":live.name if live else (row["name"] if row else "Unbekannter Server"),
            "member_count":members,"bot_installed":bool(live),"eligible":members>=MIN_MEMBERS,
            "enabled":bool(row and row["enabled"]),"ad_channel_name":row.get("ad_channel_name") if row else None,
            "admin_role_name":row.get("admin_role_name") if row else None,
            "ad_channel_ready":bool(readiness.get("ready")),
            "publicly_visible":bool(readiness.get("publicly_visible")),
            "missing_bot_permissions":readiness.get("missing_bot_permissions",[]),
            "readiness_problems":readiness.get("problems",[]),
        })
    result.sort(key=lambda x:x["member_count"],reverse=True); return result

@app.get("/api/servers/{guild_id}/readiness")
async def api_server_readiness(request:Request,guild_id:str):
    user=await user_or_401(request)
    if guild_id not in await allowed_guild_ids(user): raise HTTPException(403,"You do not manage this server.")
    guild=bot.get_guild(int(guild_id))
    if not guild: raise HTTPException(409,"AdVance is not installed on this server.")
    await upsert_guild(guild)
    row=await db.execute("SELECT * FROM guilds WHERE id=?",(guild_id,),fetch=True)
    channel=guild.get_channel(int(row["ad_channel_id"])) if row and row.get("ad_channel_id") else None
    from .services import channel_readiness, format_channel_readiness_error
    check=channel_readiness(guild,channel)
    return {
        "guild_id": guild_id,
        "guild_name": guild.name,
        "member_count": guild.member_count or 0,
        "min_members": MIN_MEMBERS,
        "eligible": is_eligible_guild(guild),
        "enabled": bool(row and row.get("enabled")),
        "ad_channel_id": str(channel.id) if channel else None,
        "ad_channel_name": channel.name if channel else None,
        "ready": bool(check["ready"] and is_eligible_guild(guild) and row and row.get("enabled")),
        "publicly_visible": check["publicly_visible"],
        "missing_bot_permissions": check["missing_bot_permissions"],
        "missing_bot_permission_keys": check["missing_bot_permission_keys"],
        "problems": check["problems"],
        "message": format_channel_readiness_error(guild,channel),
    }


@app.get("/api/servers/{guild_id}/channels")
async def api_channels(request:Request,guild_id:str):
    user=await user_or_401(request)
    if guild_id not in await allowed_guild_ids(user): raise HTTPException(403,"You do not manage this server.")
    guild=bot.get_guild(int(guild_id))
    if not guild: raise HTTPException(409,"AdVance is not installed on this server.")
    from .services import channel_readiness
    out=[]
    for c in guild.text_channels:
        check=channel_readiness(guild,c)
        out.append({
            "id":str(c.id), "name":c.name, "ready":check["ready"],
            "publicly_visible":check["publicly_visible"],
            "missing_bot_permissions":check["missing_bot_permissions"],
            "problems":check["problems"],
        })
    return out

@app.get("/api/servers/{guild_id}/roles")
async def api_roles(request:Request,guild_id:str):
    user=await user_or_401(request)
    if guild_id not in await allowed_guild_ids(user): raise HTTPException(403,"You do not manage this server.")
    guild=bot.get_guild(int(guild_id))
    if not guild: raise HTTPException(409,"AdVance is not installed on this server.")
    return [{"id":str(r.id),"name":r.name} for r in guild.roles if not r.is_default() and not r.managed and r < guild.me.top_role]

@app.post("/api/servers/{guild_id}/setup-channel")
async def api_setup_channel(request:Request,guild_id:str,body:ChannelBody):
    user=await user_or_401(request)
    if guild_id not in await allowed_guild_ids(user): raise HTTPException(403,"You do not manage this server.")
    guild=bot.get_guild(int(guild_id))
    if not guild: raise HTTPException(409,"Install AdVance on this server first.")
    if not is_eligible_guild(guild): raise HTTPException(400,f"Server needs at least {MIN_MEMBERS} members.")
    channel=guild.get_channel(int(body.channel_id))
    import discord
    if not isinstance(channel,discord.TextChannel): raise HTTPException(400,"Choose a text channel.")
    try:
        row=await configure_channel(guild,channel)
    except ValueError as exc: raise HTTPException(400,str(exc)) from exc
    from .services import channel_readiness
    check=channel_readiness(guild,channel)
    return {"ok":True,"ready":bool(check["ready"]),"problems":check["problems"],"missing_bot_permissions":check["missing_bot_permissions"]}

@app.post("/api/servers/{guild_id}/setup-role")
async def api_setup_role(request:Request,guild_id:str,body:RoleBody):
    user=await user_or_401(request)
    if guild_id not in await allowed_guild_ids(user): raise HTTPException(403,"You do not manage this server.")
    guild=bot.get_guild(int(guild_id))
    if not guild: raise HTTPException(409,"Install AdVance on this server first.")
    member=guild.get_member(int(user["discord_user_id"]))
    if member is None:
        try: member=await guild.fetch_member(int(user["discord_user_id"]))
        except (discord.NotFound, discord.Forbidden, discord.HTTPException): member=None
    from .services import is_manager
    if not member or not is_manager(member): raise HTTPException(403,"Only the server owner or members with Manage Server can change the AdVance admin role.")
    role=guild.get_role(int(body.role_id))
    if not role: raise HTTPException(404,"Role not found.")
    try: await configure_admin_role(guild,role)
    except ValueError as exc: raise HTTPException(400,str(exc)) from exc
    return {"ok":True}

@app.get("/api/campaigns/cooldown")
async def api_campaign_cooldown(request: Request):
    user = await user_or_401(request)
    plan = await get_user_plan(str(user["discord_user_id"]))
    return await get_manual_publish_status(str(user["discord_user_id"]), plan)

@app.get("/api/campaigns")
async def api_campaigns(request:Request):
    user=await user_or_401(request); allowed=await allowed_guild_ids(user)
    global_status = await get_manual_publish_status(str(user["discord_user_id"]), await get_user_plan(str(user["discord_user_id"])))
    rows=[]
    for gid in allowed:
        data=await db.execute("""SELECT c.*,g.name guild_name,COALESCE((SELECT SUM(p.clicks) FROM placements p WHERE p.campaign_id=c.id),0) clicks,COALESCE((SELECT SUM(p.target_audience) FROM placements p WHERE p.campaign_id=c.id AND p.removed_at IS NULL),0) delivered_reach,COALESCE((SELECT COUNT(*) FROM placements p WHERE p.campaign_id=c.id AND p.removed_at IS NULL),0) placement_count FROM campaigns c JOIN guilds g ON g.id=c.guild_id WHERE c.guild_id=? AND c.kind!='private' ORDER BY c.id DESC LIMIT 50""",(gid,),fetchall=True)
        for item in data:
            item["global_last_manual_push_at"] = global_status.get("last_manual_push_at")
            item["global_cooldown_remaining_seconds"] = global_status.get("remaining_seconds", 0)
            item["global_daily_used"] = global_status.get("daily_used", 0)
            item["global_daily_limit"] = global_status.get("daily_limit", 0)
        rows.extend(data)
    # Private Ads are anchored to an internal routing guild, not necessarily one
    # managed by the advertiser. Show them by creator ownership instead.
    private_rows = await db.execute("""SELECT c.*,g.name guild_name,COALESCE((SELECT SUM(p.clicks) FROM placements p WHERE p.campaign_id=c.id),0) clicks,COALESCE((SELECT SUM(p.target_audience) FROM placements p WHERE p.campaign_id=c.id AND p.removed_at IS NULL),0) delivered_reach,COALESCE((SELECT COUNT(*) FROM placements p WHERE p.campaign_id=c.id AND p.removed_at IS NULL),0) placement_count FROM campaigns c JOIN guilds g ON g.id=c.guild_id WHERE c.kind='private' AND c.creator_user_id=? ORDER BY c.id DESC LIMIT 50""",(str(user["discord_user_id"]),),fetchall=True)
    for item in private_rows or []:
        item["global_last_manual_push_at"] = global_status.get("last_manual_push_at")
        item["global_cooldown_remaining_seconds"] = global_status.get("remaining_seconds", 0)
        item["global_daily_used"] = global_status.get("daily_used", 0)
        item["global_daily_limit"] = global_status.get("daily_limit", 0)
    rows.extend(private_rows or [])
    rows.sort(key=lambda x:x["id"],reverse=True); return rows[:100]

@app.get("/api/network/active-ads")
async def network_active_ads(request:Request):
    await user_or_401(request)
    return await db.execute("""SELECT c.id,c.title,c.badge,c.image_url,c.kind,c.plan,c.created_at,g.name source_name,p.target_audience,p.target_channel_name,p.posted_at,pg.name target_name FROM campaigns c JOIN guilds g ON g.id=c.guild_id JOIN placements p ON p.campaign_id=c.id JOIN guilds pg ON pg.id=p.target_guild_id WHERE c.status='active' AND p.removed_at IS NULL ORDER BY p.posted_at DESC LIMIT 100""",fetchall=True)

@app.post("/api/campaigns")
async def create_web_campaign(request:Request,body:CampaignCreateWeb):
    user=await user_or_401(request)
    allowed=await allowed_guild_ids(user)
    if body.guild_id not in allowed: raise HTTPException(403,"You do not manage this server.")
    guild=bot.get_guild(int(body.guild_id))
    if not guild: raise HTTPException(409,"AdVance is not installed on this server.")
    row=await db.execute("SELECT * FROM guilds WHERE id=?",(body.guild_id,),fetch=True)
    if not row or not row["enabled"]: raise HTTPException(400,"Configure an ad channel first.")
    plan=await get_user_plan(user["discord_user_id"])
    # Website campaign access is already gated above by the OAuth managed-guild
    # snapshot: auth_callback only puts guilds in this list when the signed-in
    # user is owner, Administrator, or has Manage Server. Re-checking a bot-side
    # Member cache here could reject a valid manager after Discord role changes,
    # even though `/ad-create` and `/set-up` work. Keep the configured ad role as
    # the permission gate for Discord slash commands; the website manager gate is
    # the OAuth permission snapshot validated by `allowed_guild_ids`.
    publish_status = await get_manual_publish_status(str(user["discord_user_id"]), plan)
    if not publish_status["allowed"]:
        raise HTTPException(429, publish_status["message"], headers={"Retry-After": str(max(1, publish_status.get("remaining_seconds", 0)))})
    cid = None
    try:
        cid=await create_campaign(user_id=user["discord_user_id"],guild=guild,badge=body.badge,title=body.title,description=body.description,image_url=body.image_url, image_urls=body.image_urls, accent_color=body.accent_color, button_color=body.button_color, cta_label=body.cta_label, cta_url=body.cta_url, visit_server_url=body.visit_server_url, add_friend_url=body.add_friend_url, ad_layout=body.ad_layout, text_scale=body.text_scale, bold_words=body.bold_words, italic_words=body.italic_words, creative_layout=body.creative_layout, auto_publish=body.auto_publish, requested_reach=body.requested_reach)
        result=await start_campaign(bot,cid,guild)
    except ValueError as exc:
        if cid is not None:
            await db.execute("DELETE FROM campaigns WHERE id=? AND status='draft' AND NOT EXISTS (SELECT 1 FROM placements WHERE campaign_id=?)", (cid,cid))
        await delete_uploaded_assets(body.image_urls or ([body.image_url] if body.image_url else []))
        raise HTTPException(429 if "allows one manual" in str(exc) or "manual launches/pushes" in str(exc) or "daily pushes" in str(exc) else 400,str(exc)) from exc
    return {"id":cid,"plan":plan,**result}

@app.post("/api/campaigns/start")
async def api_start(request:Request,body:CampaignAction):
    user=await user_or_401(request); c=await db.execute("SELECT guild_id FROM campaigns WHERE id=?",(body.campaign_id,),fetch=True)
    if not c or c["guild_id"] not in await allowed_guild_ids(user): raise HTTPException(403,"Campaign not found or access denied.")
    guild=bot.get_guild(int(c["guild_id"]))
    if not guild: raise HTTPException(409,"AdVance is not connected to this server.")
    try: return await start_campaign(bot,body.campaign_id,guild)
    except ValueError as exc: raise HTTPException(400,str(exc)) from exc

@app.post("/api/campaigns/stop")
async def api_stop(request:Request,body:CampaignAction):
    user=await user_or_401(request); c=await db.execute("SELECT guild_id,creator_user_id,kind FROM campaigns WHERE id=?",(body.campaign_id,),fetch=True)
    if not c:
        raise HTTPException(404,"Campaign not found or access denied.")
    if c.get("kind") == "private":
        allowed = str(c.get("creator_user_id") or "") == str(user["discord_user_id"])
    else:
        allowed = c["guild_id"] in await allowed_guild_ids(user)
    if not allowed: raise HTTPException(403,"Campaign not found or access denied.")
    if not await stop_campaign(bot,body.campaign_id,c["guild_id"]): raise HTTPException(404,"Active campaign not found.")
    return {"ok":True}

@app.delete("/api/campaigns/{campaign_id}")
async def api_delete_campaign(campaign_id: int, request: Request):
    user = await user_or_401(request)
    campaign = await db.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,), fetch=True)
    if not campaign or str(campaign.get("creator_user_id") or "") != str(user["discord_user_id"]):
        raise HTTPException(404, "Ad not found or access denied.")
    # Network ads must still belong to a server this account manages. Private
    # ads use an internal routing guild, so creator ownership is the gate there.
    if campaign.get("kind") != "private" and str(campaign.get("guild_id")) not in await allowed_guild_ids(user):
        raise HTTPException(403, "You no longer manage the server that owns this ad.")
    if campaign.get("status") == "active":
        await stop_campaign(bot, campaign_id, str(campaign["guild_id"]))
    # Remove every ad-specific record, including reports and push history.
    placement_ids = await db.execute("SELECT id FROM placements WHERE campaign_id=?", (campaign_id,), fetchall=True)
    report_count = 0
    for placement in placement_ids or []:
        count_row = await db.execute("SELECT COUNT(*) AS n FROM reports WHERE placement_id=?", (placement["id"],), fetch=True)
        report_count += int((count_row or {}).get("n", 0) or 0)
        await db.execute("DELETE FROM reports WHERE placement_id=?", (placement["id"],))
    await cleanup_campaign_media(campaign)
    await db.execute("DELETE FROM push_events WHERE campaign_id=?", (campaign_id,))
    await db.execute("DELETE FROM placements WHERE campaign_id=?", (campaign_id,))
    if campaign.get("private_order_id"):
        await redact_private_order_payload(int(campaign["private_order_id"]))
    await db.execute("DELETE FROM campaigns WHERE id=?", (campaign_id,))
    return {"ok": True, "deleted_campaign_id": campaign_id, "deleted_reports": report_count}


@app.post("/api/campaigns/push")
async def api_push(request:Request,body:CampaignAction):
    user=await user_or_401(request)
    c=await db.execute("SELECT guild_id,creator_user_id,status,kind FROM campaigns WHERE id=?",(body.campaign_id,),fetch=True)
    if not c or str(c.get("creator_user_id") or "") != str(user["discord_user_id"]):
        raise HTTPException(403,"Campaign not found or access denied.")
    if c.get("kind") != "private" and c["guild_id"] not in await allowed_guild_ids(user):
        raise HTTPException(403,"Campaign not found or access denied.")
    guild=bot.get_guild(int(c["guild_id"]))
    if not guild: raise HTTPException(409,"AdVance is not connected to this server.")
    try:
        return await republish_campaign(bot,body.campaign_id,guild,automatic=False)
    except ValueError as exc:
        raise HTTPException(400,str(exc)) from exc

async def stripe_request(path, data=None, method="POST"):
    if not STRIPE_SECRET_KEY: raise HTTPException(503,"Stripe is not configured yet. Add STRIPE_SECRET_KEY on Render.")
    if not STRIPE_SECRET_KEY.startswith(("sk_test_", "sk_live_")):
        raise HTTPException(503,"STRIPE_SECRET_KEY must be a Stripe Secret key (sk_test_... for Sandbox/Test mode or sk_live_... for live mode). A publishable key beginning pk_ cannot create Checkout Sessions.")
    async with httpx.AsyncClient(timeout=30) as client:
        response=await client.request(method.upper(), f"https://api.stripe.com/v1/{path}", auth=(STRIPE_SECRET_KEY,""), data=data if method.upper() != "GET" else None)
        if response.status_code>=400:
            try: detail=response.json().get("error",{}).get("message","Stripe request failed")
            except Exception: detail="Stripe request failed"
            if response.status_code == 401:
                detail="Stripe rejected the secret key. For Sandbox, copy the sk_test_ secret key from the same Stripe Sandbox/workspace into Render's STRIPE_SECRET_KEY. Do not use a pk_test_ publishable key."
            raise HTTPException(502,detail)
        return response.json()

STRIPE_PLAN_IDS = {"gold", "diamond", "max"}
STRIPE_PLAN_PRICES = {"gold": GOLD_PRICE_CENTS, "diamond": DIAMOND_PRICE_CENTS, "max": MAX_PRICE_CENTS}


async def _resolve_stripe_price_id(plan: str) -> str:
    """Resolve a configured Stripe Price ID, or a Product ID's monthly default price.

    Stripe's `items[0][price]` must be a `price_...` identifier. This also tolerates
    the common dashboard mistake of pasting a `prod_...` identifier into an env var.
    """
    plan = str(plan or "").lower().strip()
    configured = str(STRIPE_PLAN_PRICE_IDS.get(plan) or "").strip()
    if plan not in STRIPE_PLAN_IDS or not configured:
        raise HTTPException(503, f"Stripe price is not configured for {plan or 'this plan'}. Set STRIPE_{plan.upper()}_PRICE_ID in Render.")
    price_id = configured
    if configured.startswith("prod_"):
        product = await stripe_request(f"products/{configured}", {}, method="GET")
        default_value = product.get("default_price")
        if isinstance(default_value, dict):
            price_id = str(default_value.get("id") or "")
        elif isinstance(default_value, str):
            price_id = default_value
        if not price_id.startswith("price_"):
            # A Product may not have default_price assigned. Select its unique
            # active monthly Price that matches the configured AdVance plan amount.
            listing = await stripe_request(f"prices?product={configured}&active=true&limit=100", {}, method="GET")
            candidates = [item for item in (listing.get("data") or []) if
                item.get("active") and item.get("currency") == STRIPE_CURRENCY
                and int(item.get("unit_amount") or -1) == int(STRIPE_PLAN_PRICES[plan])
                and str((item.get("recurring") or {}).get("interval") or "") == "month"]
            if len(candidates) != 1:
                raise HTTPException(503, f"{configured} is a Stripe Product, not a Price, and it has no unique active monthly {plan.title()} price at {STRIPE_CURRENCY.upper()} {STRIPE_PLAN_PRICES[plan]/100:.2f}. Set STRIPE_{plan.upper()}_PRICE_ID to the matching price_… ID in Render.")
            price_id = str(candidates[0].get("id") or "")
    if not price_id.startswith("price_"):
        raise HTTPException(503, f"STRIPE_{plan.upper()}_PRICE_ID must be a Stripe price_… ID (or a prod_… product with a matching monthly default price).")
    price = await stripe_request(f"prices/{price_id}", {}, method="GET")
    recurring = price.get("recurring") or {}
    if not price.get("active") or price.get("currency") != STRIPE_CURRENCY or int(price.get("unit_amount") or -1) != int(STRIPE_PLAN_PRICES[plan]) or str(recurring.get("interval") or "") != "month":
        raise HTTPException(503, f"Stripe price {price_id} does not match the active monthly {plan.title()} plan configured at {STRIPE_CURRENCY.upper()} {STRIPE_PLAN_PRICES[plan]/100:.2f}. No plan was changed.")
    return price_id


async def _sync_subscription_record(subscription: dict, fallback_user_id: str | None = None, fallback_plan: str | None = None) -> dict | None:
    """Synchronize plan entitlements only from a Stripe subscription state.

    A new/updated entitlement is usable only while Stripe reports active or
    trialing. Failed/incomplete subscriptions remain stored for support but
    get_user_plan treats them as Free.
    """
    metadata = subscription.get("metadata") or {}
    user_id = str(metadata.get("user_id") or fallback_user_id or "").strip()
    items = ((subscription.get("items") or {}).get("data") or [])
    actual_price_id = ""
    if items:
        price_value = items[0].get("price") or {}
        actual_price_id = str(price_value.get("id") if isinstance(price_value, dict) else price_value or "")
    configured_plan = next((name for name, price_id in STRIPE_PLAN_PRICE_IDS.items() if price_id and price_id.startswith("price_") and price_id == actual_price_id), None)
    if not configured_plan and actual_price_id:
        # If Render currently contains a prod_… value, resolve its default price
        # before matching a hosted Stripe plan switch. Fail closed to metadata only
        # for subscriptions whose price was created inline by AdVance Checkout.
        for candidate_plan, configured_id in STRIPE_PLAN_PRICE_IDS.items():
            if not str(configured_id or "").startswith("prod_"):
                continue
            try:
                if await _resolve_stripe_price_id(candidate_plan) == actual_price_id:
                    configured_plan = candidate_plan
                    break
            except HTTPException as exc:
                print(f"[AdVance] Stripe plan-price mapping is not usable for {candidate_plan}: {exc.detail}")
    # When a customer switches in Stripe's hosted portal, the price ID is the
    # canonical plan source. Metadata can lag or still name the previous tier.
    plan = str(configured_plan or metadata.get("plan") or fallback_plan or "").lower().strip()
    if not user_id or plan not in STRIPE_PLAN_IDS:
        return None
    status = str(subscription.get("status") or "inactive").lower()
    customer = subscription.get("customer")
    sub_id = subscription.get("id")
    period_end = subscription.get("current_period_end")
    period_iso = datetime.fromtimestamp(int(period_end), timezone.utc).isoformat() if period_end else None
    allowance = 2 if plan == "gold" else 5
    old = await db.execute("SELECT * FROM subscriptions WHERE discord_user_id=?", (user_id,), fetch=True)
    # An active admin grant takes precedence over Stripe events until the grant
    # expires. This prevents subscription refreshes or delayed webhooks from
    # silently removing a manually granted tier.
    if old and str(old.get("grant_source") or "").lower() == "admin" and str(old.get("status") or "").lower() in {"active", "trialing"}:
        grant_expiry = _utc_datetime(old.get("current_period_end"))
        if not grant_expiry or grant_expiry > datetime.now(timezone.utc):
            return {"user_id": user_id, "plan": str(old.get("plan") or "free"), "status": str(old.get("status") or "active"), "current_period_end": old.get("current_period_end"), "ignored_admin_grant": True}
    # Stripe can deliver old subscription events after a replacement subscription
    # has become active. Never let a stale canceled/incomplete subscription revoke
    # or overwrite a different currently entitled subscription for this user.
    incoming_sub_id = str(sub_id or "")
    old_sub_id = str((old or {}).get("stripe_subscription_id") or "")
    old_period = parse_iso((old or {}).get("current_period_end") or "")
    if old_period and old_period.tzinfo is None:
        old_period = old_period.replace(tzinfo=timezone.utc)
    old_is_entitled = bool(
        old and old.get("status") in {"active", "trialing"}
        and (not old_period or old_period > datetime.now(timezone.utc))
    )
    if old_is_entitled and old_sub_id and incoming_sub_id and old_sub_id != incoming_sub_id:
        if status not in {"active", "trialing"} or status in {"canceled", "incomplete", "incomplete_expired", "past_due", "unpaid", "paused"}:
            print(f"[AdVance] Ignoring stale Stripe subscription event {incoming_sub_id} for {user_id}; {old_sub_id} remains active.")
            return {"user_id": user_id, "plan": str(old.get("plan") or "free"), "status": str(old.get("status") or "active"), "current_period_end": old.get("current_period_end"), "ignored_stale_event": True}
        # A user should not have two paid AdVance subscriptions concurrently;
        # if a second ID appears while the saved one is still entitled, retain
        # the current subscription instead of silently changing entitlements.
        print(f"[AdVance] Ignoring unexpected second active Stripe subscription {incoming_sub_id} for {user_id}.")
        return {"user_id": user_id, "plan": str(old.get("plan") or "free"), "status": str(old.get("status") or "active"), "current_period_end": old.get("current_period_end"), "ignored_stale_event": True}
    reset = not old or old.get("current_period_end") != period_iso or old_sub_id != incoming_sub_id
    await db.execute(
        """INSERT INTO subscriptions(discord_user_id,plan,status,stripe_customer_id,stripe_subscription_id,current_period_end,grant_source,private_ads_allowance,private_ads_used,updated_at)
           VALUES (?,?,?,?,?,?,'stripe',?,?,?) ON CONFLICT(discord_user_id) DO UPDATE SET plan=excluded.plan,status=excluded.status,stripe_customer_id=excluded.stripe_customer_id,stripe_subscription_id=excluded.stripe_subscription_id,current_period_end=excluded.current_period_end,grant_source='stripe',private_ads_allowance=excluded.private_ads_allowance,private_ads_used=CASE WHEN ? THEN 0 ELSE subscriptions.private_ads_used END,updated_at=excluded.updated_at""",
        (user_id, plan, status, customer, sub_id, period_iso, allowance, 0, db.now_iso(), reset),
    )
    if status in {"active", "trialing"}:
        # Keep saved ads aligned with the latest confirmed plan so MAX automation
        # works on existing campaigns after purchasing/upgrading.
        await db.execute("UPDATE campaigns SET plan=? WHERE creator_user_id=?", (plan, user_id))
    return {"user_id": user_id, "plan": plan, "status": status, "current_period_end": period_iso}


def _validate_private_creative(plan: str, body: PrivateAdCreate) -> dict:
    """Validate all private-ad creative controls before charging the user."""
    tier = str(plan or "free").lower()
    if tier not in {"free", "gold", "diamond", "max"}:
        tier = "free"
    supports_gold = tier in {"gold", "diamond", "max"}
    supports_diamond = tier in {"diamond", "max"}
    supports_max = tier == "max"
    standard = "#635BFF"
    badge = (body.badge or "").strip() or None
    accent = (body.accent_color or "").strip() or standard
    button_color = (body.button_color or "").strip() or standard
    layout = (body.ad_layout or "classic").strip().lower()
    creative_layout = normalize_creative_layout(body.creative_layout, tier, layout)
    cta_label = (body.cta_label or "Join Server").strip()
    custom_urls = [((body.cta_url or "").strip()), ((body.visit_server_url or "").strip()), ((body.add_friend_url or "").strip())]
    text_scale = float(body.text_scale or 1.0)
    bold_words = [str(x).strip()[:32] for x in (body.bold_words or []) if str(x).strip()][:12]
    italic_words = [str(x).strip()[:32] for x in (body.italic_words or []) if str(x).strip()][:12]

    if badge and not supports_gold:
        raise HTTPException(400, "Custom badges require Gold or higher.")
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", accent):
        raise HTTPException(400, "Accent color must be a valid hex color such as #D6A64F.")
    if not supports_gold and accent.lower() != standard.lower():
        raise HTTPException(400, "Custom accent color requires Gold or higher.")
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", button_color):
        raise HTTPException(400, "Button color must be a valid hex color such as #635BFF.")
    if button_color.lower() != standard.lower():
        raise HTTPException(400, "Custom in-art CTA buttons were removed. Use the Diamond poster editor for layout; live Discord link buttons are shown below the poster.")
    if cta_label != "Join Server":
        raise HTTPException(400, "The action button label is fixed to Join Server on all plans.")
    if layout != "classic":
        raise HTTPException(400, "Choose the poster layout in the Diamond editor; separate layout presets were removed.")
    if not 0.90 <= text_scale <= 1.20:
        raise HTTPException(400, "Overall text size must be between 90% and 120%. Diamond/MAX per-element text sizes are set in the poster editor.")
    if not supports_gold and abs(text_scale - 1.0) > 0.001:
        raise HTTPException(400, "Text size controls require Gold or higher.")
    if bold_words and not supports_gold:
        raise HTTPException(400, "Bold keyword formatting requires Gold or higher.")
    if italic_words:
        raise HTTPException(400, "Separate italic-word controls were removed. Use the Diamond editor to customize the poster elements.")
    if any(custom_urls) and not supports_max:
        raise HTTPException(400, "Individual button target URLs require MAX.")
    for target in custom_urls:
        if target and not is_valid_http_url(target):
            raise HTTPException(400, "Every custom button target must be a valid http(s) URL.")
    if body.auto_publish and not supports_max:
        raise HTTPException(400, "Automatic republishing every 3 hours is exclusive to MAX.")
    for image in list(body.image_urls or []) + ([body.image_url] if body.image_url else []):
        if image and not is_valid_http_url(str(image).strip()):
            raise HTTPException(400, "Every image must be a valid http(s) URL.")
    return {
        "plan": tier, "badge": badge, "accent_color": accent,
        "button_color": standard,
        "cta_label": "Join Server",
        "cta_url": custom_urls[0] or None if supports_max else None,
        "visit_server_url": custom_urls[1] or None if supports_max else None,
        "add_friend_url": custom_urls[2] or None if supports_max else None,
        "auto_publish": bool(body.auto_publish and supports_max),
        "ad_layout": "classic",
        "text_scale": text_scale if supports_gold else 1.0,
        "bold_words": bold_words if supports_gold else [],
        "italic_words": [],
        "creative_layout": creative_layout,
    }


@app.post("/api/upgrade/checkout")
async def upgrade_checkout(request:Request,body:UpgradeCreate):
    user=await user_or_401(request); plan=body.plan.lower().strip()
    prices={"gold":GOLD_PRICE_CENTS,"diamond":DIAMOND_PRICE_CENTS,"max":MAX_PRICE_CENTS}
    if plan not in prices: raise HTTPException(400,"Choose Gold, Diamond or MAX.")
    existing=await db.execute("SELECT * FROM subscriptions WHERE discord_user_id=?",(user["discord_user_id"],),fetch=True)

    # Active subscription changes always go through a hosted Stripe Billing Portal
    # confirmation. Never change local entitlements in response to the button click.
    if existing and existing.get("stripe_subscription_id") and existing.get("status") in {"active", "trialing"}:
        try:
            current = await stripe_request(f"subscriptions/{existing['stripe_subscription_id']}", {}, method="GET")
            current_status = str(current.get("status") or "inactive").lower()
            items = ((current.get("items") or {}).get("data") or [])
            if current_status not in {"active", "trialing"}:
                await _sync_subscription_record(current, user["discord_user_id"], str(existing.get("plan") or ""))
                if current_status not in {"canceled", "incomplete_expired"}:
                    raise HTTPException(409, "Stripe reports that your current subscription needs attention. Use Manage subscription before switching plans; AdVance has not changed your plan.")
                # A terminal subscription is handled by a new Checkout Session below.
            else:
                if len(items) != 1:
                    raise HTTPException(409, "This Stripe subscription has multiple items and cannot be switched automatically. Contact AdVance support; no plan was changed.")
                current_sync = await _sync_subscription_record(current, user["discord_user_id"], str(existing.get("plan") or ""))
                current_plan = str((current_sync or {}).get("plan") or existing.get("plan") or "free").lower()
                if current_plan == plan:
                    return {"ok": True, "switched": True, "unchanged": True, "plan": current_plan, "status": current_status}

                target_price_id = ""
                if STRIPE_PLAN_PRICE_IDS.get(plan):
                    target_price_id = await _resolve_stripe_price_id(plan)
                if not target_price_id or not STRIPE_BILLING_PORTAL_CONFIGURATION_ID:
                    missing = []
                    if not target_price_id:
                        missing.append(f"STRIPE_{plan.upper()}_PRICE_ID")
                    if not STRIPE_BILLING_PORTAL_CONFIGURATION_ID:
                        missing.append("STRIPE_BILLING_PORTAL_CONFIGURATION_ID")
                    raise HTTPException(503, "Secure Stripe plan switching is not configured yet. Set " + " and ".join(missing) + " in Render and allow the Gold, Diamond and MAX prices in your Stripe Customer Portal configuration. No plan was changed.")
                customer = current.get("customer") or existing.get("stripe_customer_id")
                if isinstance(customer, dict):
                    customer = customer.get("id")
                item_id = str(items[0].get("id") or "")
                if not customer or not item_id:
                    raise HTTPException(502, "Stripe did not return the existing customer and subscription item required for a secure plan change. No plan was changed.")
                return_url = f"{WEB_BASE_URL}/#/upgrade?billing_return=1&target_plan={plan}"
                portal = await stripe_request("billing_portal/sessions", {
                    "customer": str(customer),
                    "configuration": STRIPE_BILLING_PORTAL_CONFIGURATION_ID,
                    "return_url": return_url,
                    "flow_data[type]": "subscription_update_confirm",
                    "flow_data[subscription_update_confirm][subscription]": str(current.get("id") or existing["stripe_subscription_id"]),
                    "flow_data[subscription_update_confirm][items][0][id]": item_id,
                    "flow_data[subscription_update_confirm][items][0][price]": target_price_id,
                    "flow_data[subscription_update_confirm][items][0][quantity]": "1",
                    "flow_data[after_completion][type]": "redirect",
                    "flow_data[after_completion][redirect][return_url]": return_url,
                })
                if not portal.get("url"):
                    raise HTTPException(502, "Stripe did not return a secure plan-confirmation page. No plan was changed.")
                return {"url": portal["url"], "portal": True, "requires_confirmation": True}
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(502, f"Could not prepare Stripe's plan-confirmation page: {type(exc).__name__}. No plan was changed.") from exc

    if existing and existing.get("stripe_subscription_id") and existing.get("status") in {"past_due", "unpaid", "incomplete", "paused"}:
        raise HTTPException(409, "Your existing Stripe subscription is not fully active. Open Manage subscription to fix payment or cancellation before starting another subscription.")

    session=await stripe_request("checkout/sessions",{
        "mode":"subscription",
        "success_url":f"{WEB_BASE_URL}/#/upgrade?success=1&session_id={{CHECKOUT_SESSION_ID}}",
        "cancel_url":f"{WEB_BASE_URL}/#/upgrade?cancelled=1",
        "line_items[0][price_data][currency]":STRIPE_CURRENCY,
        "line_items[0][price_data][product_data][name]":f"AdVance {plan.upper()}",
        "line_items[0][price_data][unit_amount]":prices[plan],
        "line_items[0][price_data][recurring][interval]":"month",
        "line_items[0][quantity]":"1",
        "client_reference_id":user["discord_user_id"],
        "metadata[user_id]":user["discord_user_id"],
        "metadata[plan]":plan,
        "subscription_data[metadata][user_id]":user["discord_user_id"],
        "subscription_data[metadata][plan]":plan,
    })
    if not session.get("id") or not session.get("url"):
        raise HTTPException(502, "Stripe did not return a valid subscription Checkout Session. No plan has been activated.")
    return {"url":session["url"], "session_id":session["id"]}

@app.post("/api/upgrade/confirm")
async def confirm_upgrade_checkout(request:Request, body:CheckoutConfirmBody):
    user = await user_or_401(request)
    session = await stripe_request(f"checkout/sessions/{body.session_id}", {}, method="GET")
    metadata = session.get("metadata") or {}
    checkout_user = str(metadata.get("user_id") or session.get("client_reference_id") or "")
    if checkout_user != str(user["discord_user_id"]):
        raise HTTPException(403, "This Stripe Checkout Session does not belong to the signed-in Discord account.")
    if session.get("mode") != "subscription":
        raise HTTPException(400, "This Checkout Session is not a subscription purchase.")
    failure = await db.execute(
        "SELECT event_type FROM stripe_checkout_failures WHERE checkout_session_id=? AND discord_user_id=? AND checkout_mode='subscription'",
        (body.session_id, user["discord_user_id"]), fetch=True,
    )
    if failure or session.get("status") == "expired":
        return {"confirmed": False, "failed": True, "message": "Stripe reports that this subscription checkout failed or expired. No paid plan was activated. You can try again from Plans & Billing."}
    if session.get("status") != "complete" or session.get("payment_status") not in {"paid", "no_payment_required"}:
        return {"confirmed": False, "pending": True, "message": "Stripe has not confirmed a completed subscription payment yet."}
    subscription_id = session.get("subscription")
    if isinstance(subscription_id, dict):
        subscription_id = subscription_id.get("id")
    if not subscription_id:
        return {"confirmed": False, "pending": True, "message": "Stripe has not attached a subscription to this Checkout Session yet."}
    subscription = await stripe_request(f"subscriptions/{subscription_id}", {}, method="GET")
    synced = await _sync_subscription_record(subscription, user["discord_user_id"], str(metadata.get("plan") or ""))
    if not synced or synced["status"] not in {"active", "trialing"}:
        return {"confirmed": False, "pending": True, "message": "The payment is not yet an active subscription in Stripe."}
    return {"confirmed": True, "plan": synced["plan"], "status": synced["status"]}


@app.post("/api/subscription/refresh")
async def refresh_subscription_from_stripe(request: Request):
    """Refresh the signed-in user's entitlement from Stripe's current subscription object."""
    user = await user_or_401(request)
    user_id = str(user["discord_user_id"])
    local = await db.execute("SELECT * FROM subscriptions WHERE discord_user_id=?", (user_id,), fetch=True)
    if local and str(local.get("grant_source") or "").lower() == "admin" and str(local.get("status") or "").lower() in {"active", "trialing"}:
        grant_expiry = _utc_datetime(local.get("current_period_end"))
        if not grant_expiry or grant_expiry > datetime.now(timezone.utc):
            return {"plan": await get_user_plan(user_id), "status": str(local.get("status") or "active"), "confirmed": False, "grant_source": "admin", "expires_at": local.get("current_period_end")}
    if not local or not local.get("stripe_subscription_id"):
        return {"plan": await get_user_plan(user_id), "status": str((local or {}).get("status") or "inactive"), "confirmed": False}
    current = await stripe_request(f"subscriptions/{local['stripe_subscription_id']}", {}, method="GET")
    synced = await _sync_subscription_record(current, user_id, str(local.get("plan") or ""))
    current_plan = await get_user_plan(user_id)
    return {"plan": current_plan, "subscription_plan": (synced or {}).get("plan"), "status": str(current.get("status") or "inactive"), "confirmed": str(current.get("status") or "").lower() in {"active", "trialing"}}


@app.post("/api/billing/portal")
async def billing_portal(request:Request):
    user=await user_or_401(request)
    sub=await db.execute("SELECT stripe_customer_id FROM subscriptions WHERE discord_user_id=?",(user["discord_user_id"],),fetch=True)
    if not sub or not sub.get("stripe_customer_id"):
        raise HTTPException(400,"No active Stripe customer is linked to this Discord account yet.")
    session=await stripe_request("billing_portal/sessions",{"customer":sub["stripe_customer_id"],"return_url":f"{WEB_BASE_URL}/#/upgrade"})
    if not session.get("url"):
        raise HTTPException(502, "Stripe did not return a Billing Portal URL. No billing changes were made.")
    return {"url":session["url"]}

@app.post("/api/private-ads/quote")
async def private_quote(request:Request,body:dict):
    user = await user_or_401(request)
    reach = int(body.get("requested_reach") or 0)
    if reach < 1:
        raise HTTPException(400, "Reach must be at least 1.")
    capacity = await private_network_capacity(bot)
    if capacity and reach > capacity:
        raise HTTPException(400, f"The eligible AdVance network currently has about {capacity:,} available audience.")
    price = private_ad_price_cents(reach, PRIVATE_AD_BASE_CENTS, PRIVATE_AD_PER_100_CENTS)
    plan = await get_user_plan(user["discord_user_id"])
    sub = await db.execute("SELECT * FROM subscriptions WHERE discord_user_id=?", (user["discord_user_id"],), fetch=True)
    free_remaining = max(0, int(sub["private_ads_allowance"] or 0) - int(sub["private_ads_used"] or 0)) if plan != "free" and sub and sub["status"] in {"active", "trialing"} else 0
    return {"reach": reach, "price_cents": price, "currency": STRIPE_CURRENCY, "free_credits_remaining": free_remaining, "network_capacity": capacity}


@app.post("/api/private-ads/checkout")
async def private_checkout(request:Request,body:PrivateAdCreate):
    user = await user_or_401(request)
    user_id = str(user["discord_user_id"])
    plan = await get_user_plan(user_id)
    creative = _validate_private_creative(plan, body)
    image_urls = [str(u).strip() for u in (body.image_urls or []) if str(u).strip()]
    if body.image_url and not image_urls:
        image_urls = [body.image_url.strip()]
    max_images = {"free": 1, "gold": 2, "diamond": 5, "max": 5}.get(plan, 1)
    if len(image_urls) > max_images:
        raise HTTPException(400, f"Your {plan.title()} plan allows a maximum of {max_images} images per ad.")
    if body.server_invite_url and not is_valid_invite(body.server_invite_url):
        raise HTTPException(400, "Server invite URL must be a valid Discord invite.")
    if body.requested_reach < 1:
        raise HTTPException(400, "Requested reach must be at least 1.")
    capacity = await private_network_capacity(bot)
    if capacity and body.requested_reach > capacity:
        raise HTTPException(400, f"The eligible AdVance network currently has about {capacity:,} available audience.")
    source_guild = await choose_private_source_guild(bot)
    if not source_guild:
        raise HTTPException(409, "No eligible AdVance partner server is currently available for a Private Ad.")
    price = private_ad_price_cents(body.requested_reach, PRIVATE_AD_BASE_CENTS, PRIVATE_AD_PER_100_CENTS)
    sub = await db.execute("SELECT * FROM subscriptions WHERE discord_user_id=?", (user_id,), fetch=True)
    credits = max(0, int(sub["private_ads_allowance"] or 0) - int(sub["private_ads_used"] or 0)) if plan != "free" and sub and sub["status"] in {"active", "trialing"} else 0

    campaign_args = dict(
        user_id=user_id, guild=source_guild, badge=creative["badge"], title=body.title.strip(),
        description=body.description.strip(), image_url=(image_urls[0] if image_urls else None),
        image_urls=image_urls, accent_color=creative["accent_color"], button_color=creative["button_color"],
        cta_label=creative["cta_label"], cta_url=creative["cta_url"],
        visit_server_url=creative["visit_server_url"], add_friend_url=creative["add_friend_url"],
        auto_publish=creative["auto_publish"], ad_layout=creative["ad_layout"],
        text_scale=creative["text_scale"], bold_words=creative["bold_words"], italic_words=creative["italic_words"], creative_layout=creative["creative_layout"],
        requested_reach=body.requested_reach, kind="private", price_cents=price,
        enforce_source_reach=False, plan_override=plan,
        invite_override=body.server_invite_url or None,
    )

    # Reserve a free credit atomically. Concurrent browser tabs cannot both use
    # the final credit; if reservation fails this request goes through Stripe.
    if credits > 0:
        reservation = await db.execute(
            "UPDATE subscriptions SET private_ads_used=private_ads_used+1,updated_at=? WHERE discord_user_id=? AND status IN ('active','trialing') AND private_ads_used < private_ads_allowance RETURNING discord_user_id",
            (db.now_iso(), user_id), fetch=True,
        )
        if reservation:
            try:
                cid = await create_campaign(**campaign_args, payment_status="free")
                if body.server_invite_url:
                    await db.execute("UPDATE campaigns SET invite_url=? WHERE id=?", (body.server_invite_url, cid))
                await db.execute("UPDATE campaigns SET status='ready' WHERE id=?", (cid,))
                return {"free": True, "campaign_id": cid, "charged_cents": 0, "routing_server": source_guild.id}
            except Exception as exc:
                await db.execute("UPDATE subscriptions SET private_ads_used=CASE WHEN private_ads_used>0 THEN private_ads_used-1 ELSE 0 END,updated_at=? WHERE discord_user_id=?", (db.now_iso(), user_id))
                await delete_uploaded_assets(image_urls)
                if isinstance(exc, HTTPException):
                    raise
                if isinstance(exc, ValueError):
                    raise HTTPException(400, str(exc)) from exc
                raise

    # Persist the full order before creating Checkout. Stripe metadata must stay
    # small; order_id lets webhook fulfillment recover the exact server-side payload.
    order_id = await db.execute(
        """INSERT INTO private_orders(discord_user_id,guild_id,requested_reach,amount_cents,currency,status,stripe_session_id,plan,image_urls,accent_color,button_color,cta_label,cta_url,visit_server_url,add_friend_url,auto_publish,ad_layout,text_scale,bold_words,italic_words,creative_layout,server_invite_url,badge,title,description,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (user_id, str(source_guild.id), body.requested_reach, price, STRIPE_CURRENCY, "creating_checkout", None, plan,
         json.dumps(image_urls), creative["accent_color"], creative["button_color"], creative["cta_label"],
         creative["cta_url"], creative["visit_server_url"], creative["add_friend_url"], 1 if creative["auto_publish"] else 0,
         creative["ad_layout"], creative["text_scale"], json.dumps(creative["bold_words"]), json.dumps(creative["italic_words"]), json.dumps(creative["creative_layout"]),
         body.server_invite_url, creative["badge"], body.title.strip(), body.description.strip(), db.now_iso()),
    )
    try:
        session = await stripe_request("checkout/sessions", {
            "mode": "payment",
            "success_url": f"{WEB_BASE_URL}/#/private?success=1&session_id={{CHECKOUT_SESSION_ID}}",
            "cancel_url": f"{WEB_BASE_URL}/#/private?cancelled=1",
            "line_items[0][price_data][currency]": STRIPE_CURRENCY,
            "line_items[0][price_data][product_data][name]": "AdVance Private Ad",
            "line_items[0][price_data][unit_amount]": price,
            "line_items[0][quantity]": "1",
            "client_reference_id": user_id,
            "metadata[user_id]": user_id,
            "metadata[order_type]": "private_ad",
            "metadata[plan]": plan,
            "metadata[guild_id]": str(source_guild.id),
            "metadata[order_id]": str(order_id),
        })
        if not session.get("id") or not session.get("url"):
            raise HTTPException(502, "Stripe did not return a valid Private Ad Checkout Session.")
        await db.execute(
            "UPDATE private_orders SET stripe_session_id=?,status='pending' WHERE id=? AND status='creating_checkout'",
            (session["id"], order_id),
        )
    except Exception:
        await db.execute(
            "UPDATE private_orders SET status='checkout_failed' WHERE id=? AND status='creating_checkout'",
            (order_id,),
        )
        await delete_uploaded_assets(image_urls)
        await redact_private_order_payload(int(order_id))
        raise
    return {"free": False, "order_id": order_id, "url": session["url"], "price_cents": price}

async def _fulfill_private_paid_session(session: dict) -> dict:
    """Create a Private Ad only after Stripe confirms its one-time payment.

    The unique campaigns.private_order_id key and an order-status claim protect
    webhook retries, browser return confirmation, and duplicate event delivery.
    """
    session_id = str(session.get("id") or "")
    if session.get("mode") != "payment" or session.get("status") != "complete" or session.get("payment_status") != "paid":
        return {"confirmed": False, "pending": True}
    metadata = session.get("metadata") or {}
    order = None
    metadata_order_id = metadata.get("order_id")
    if str(metadata.get("order_type") or "") == "private_ad" and str(metadata_order_id or "").isdigit():
        order = await db.execute("SELECT * FROM private_orders WHERE id=?", (int(metadata_order_id),), fetch=True)
    if not order:
        order = await db.execute("SELECT * FROM private_orders WHERE stripe_session_id=?", (session_id,), fetch=True)
    if not order or str(order.get("discord_user_id") or "") != str(metadata.get("user_id") or order.get("discord_user_id") or ""):
        raise RuntimeError("Stripe confirmed a Private Ad payment, but its AdVance order was not found or did not match.")
    if order.get("stripe_session_id") and str(order.get("stripe_session_id")) != session_id:
        raise RuntimeError("The Stripe Checkout Session does not match the saved Private Ad order.")
    if order.get("campaign_id"):
        # Repair an interrupted finalization without ever creating another ad.
        await db.execute("UPDATE campaigns SET status='ready' WHERE id=? AND status='draft'", (order["campaign_id"],))
        await db.execute("UPDATE private_orders SET status='completed' WHERE id=?", (order["id"],))
        await redact_private_order_payload(int(order["id"]))
        return {"confirmed": True, "campaign_id": order["campaign_id"], "order_id": order["id"], "already_processed": True}

    now = db.now_iso()
    stale_before = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    claim = await db.execute(
        """UPDATE private_orders SET status='processing',paid_at=COALESCE(paid_at,?)
           WHERE id=? AND campaign_id IS NULL AND (status IN ('pending','paid','failed') OR (status='processing' AND paid_at<?))
           RETURNING id""",
        (now, order["id"], stale_before), fetch=True,
    )
    if not claim:
        latest = await db.execute("SELECT * FROM private_orders WHERE id=?", (order["id"],), fetch=True)
        if latest and latest.get("campaign_id"):
            await db.execute("UPDATE campaigns SET status='ready' WHERE id=? AND status='draft'", (latest["campaign_id"],))
            await db.execute("UPDATE private_orders SET status='completed' WHERE id=?", (order["id"],))
            await redact_private_order_payload(int(order["id"]))
            return {"confirmed": True, "campaign_id": latest["campaign_id"], "order_id": order["id"], "already_processed": True}
        return {"confirmed": False, "pending": True, "order_id": order["id"], "status": (latest or {}).get("status", "processing")}

    try:
        guild = bot.get_guild(int(order["guild_id"]))
        if not guild:
            raise RuntimeError("AdVance is not currently connected to the selected distribution server; Stripe may retry fulfillment after the bot reconnects.")
        stored_plan = str(order.get("plan") or "free").lower()
        # Old pre-migration orders lacked a plan snapshot; use the current plan
        # for such legacy records when their saved creative clearly requires it.
        has_premium_creative = bool(order.get("badge")) or (order.get("accent_color") and str(order.get("accent_color")).lower() != "#635bff") or bool(order.get("cta_url") or order.get("visit_server_url") or order.get("add_friend_url") or order.get("auto_publish"))
        if stored_plan == "free" and has_premium_creative:
            current_plan = await get_user_plan(str(order["discord_user_id"]))
            if current_plan != "free":
                stored_plan = current_plan
        try:
            stored_images = json.loads(order.get("image_urls") or "[]")
        except Exception:
            stored_images = []
        try:
            bold_words = json.loads(order.get("bold_words") or "[]")
        except Exception:
            bold_words = []
        try:
            italic_words = json.loads(order.get("italic_words") or "[]")
        except Exception:
            italic_words = []
        campaign_args = dict(
            user_id=str(order["discord_user_id"]), guild=guild, badge=order.get("badge"),
            title=order.get("title") or "Private Ad", description=order.get("description") or "",
            image_url=(stored_images[0] if stored_images else None), image_urls=stored_images,
            accent_color=order.get("accent_color"), button_color=order.get("button_color") or "#635BFF",
            cta_label=order.get("cta_label") or "Join Server", cta_url=order.get("cta_url"),
            visit_server_url=order.get("visit_server_url"), add_friend_url=order.get("add_friend_url"),
            auto_publish=bool(order.get("auto_publish")), ad_layout=order.get("ad_layout") or "classic",
            text_scale=float(order.get("text_scale") or 1.0), bold_words=bold_words, italic_words=italic_words, creative_layout=order.get("creative_layout") or None,
            requested_reach=int(order["requested_reach"]), kind="private", price_cents=int(order["amount_cents"]),
            payment_status="paid", enforce_source_reach=False, plan_override=stored_plan,
            private_order_id=int(order["id"]),
            invite_override=order.get("server_invite_url") or None,
        )
        # If a prior invocation committed the campaign but crashed before linking
        # the order, recover it via the unique private_order_id instead of duplicating.
        existing_campaign = await db.execute("SELECT id FROM campaigns WHERE private_order_id=?", (order["id"],), fetch=True)
        if existing_campaign:
            campaign_id = int(existing_campaign["id"])
        else:
            campaign_id = await create_campaign(**campaign_args)
        if order.get("server_invite_url"):
            await db.execute("UPDATE campaigns SET invite_url=? WHERE id=?", (order["server_invite_url"], campaign_id))
        await db.execute("UPDATE private_orders SET campaign_id=?,status='processing' WHERE id=?", (campaign_id, order["id"]))
        await db.execute("UPDATE campaigns SET status='ready' WHERE id=? AND status='draft'", (campaign_id,))
        await db.execute("UPDATE private_orders SET status='completed' WHERE id=?", (order["id"],))
        await redact_private_order_payload(int(order["id"]))
        return {"confirmed": True, "campaign_id": campaign_id, "order_id": order["id"]}
    except Exception:
        await db.execute("UPDATE private_orders SET status='paid' WHERE id=? AND status='processing' AND campaign_id IS NULL", (order["id"],))
        raise


async def retry_paid_private_orders(limit: int = 5) -> None:
    """Recover paid Private Ads if a previous webhook ran while the Discord bot was offline."""
    if not STRIPE_SECRET_KEY or not bot.is_ready():
        return
    stale_before = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    rows = await db.execute(
        "SELECT id,stripe_session_id FROM private_orders WHERE campaign_id IS NULL AND stripe_session_id IS NOT NULL AND (status='paid' OR (status='processing' AND paid_at<?)) ORDER BY paid_at ASC LIMIT ?",
        (stale_before, max(1, min(int(limit), 20))), fetchall=True,
    )
    for row in rows:
        try:
            session = await stripe_request(f"checkout/sessions/{row['stripe_session_id']}", {}, method="GET")
            if session.get("mode") == "payment" and session.get("status") == "complete" and session.get("payment_status") == "paid":
                await _fulfill_private_paid_session(session)
        except Exception as exc:
            print(f"[AdVance] Retry for Stripe-paid Private Ad order #{row['id']} will continue: {type(exc).__name__}: {exc}")


@app.post("/api/private-ads/confirm")
async def confirm_private_checkout(request:Request, body:CheckoutConfirmBody):
    user = await user_or_401(request)
    session = await stripe_request(f"checkout/sessions/{body.session_id}", {}, method="GET")
    metadata = session.get("metadata") or {}
    session_user = str(metadata.get("user_id") or session.get("client_reference_id") or "")
    if session_user != str(user["discord_user_id"]):
        raise HTTPException(403, "This Stripe Checkout Session does not belong to the signed-in Discord account.")
    if session.get("mode") != "payment":
        raise HTTPException(400, "This Checkout Session is not a one-time Private Ad purchase.")
    failure = await db.execute(
        "SELECT event_type FROM stripe_checkout_failures WHERE checkout_session_id=? AND discord_user_id=? AND checkout_mode='payment'",
        (body.session_id, user["discord_user_id"]), fetch=True,
    )
    order = await db.execute("SELECT id,status FROM private_orders WHERE stripe_session_id=? AND discord_user_id=?", (body.session_id, user["discord_user_id"]), fetch=True)
    if failure or session.get("status") == "expired" or (order and order.get("status") in {"payment_failed", "expired", "checkout_failed"}):
        return {"confirmed": False, "failed": True, "message": "Stripe reports that this Private Ad payment failed or expired. No paid campaign was queued. You can safely start a new Private Ad checkout."}
    if not order:
        raise HTTPException(404, "Private Ad order not found for this account.")
    if session.get("status") != "complete" or session.get("payment_status") != "paid":
        return {"confirmed": False, "pending": True, "message": "Stripe has not confirmed the Private Ad payment yet."}
    try:
        result = await _fulfill_private_paid_session(session)
    except Exception as exc:
        print(f"[AdVance] Private Ad confirmation fulfillment failed: {type(exc).__name__}: {exc}")
        raise HTTPException(409, "Payment is confirmed by Stripe, but AdVance has not finished queueing the ad yet. The webhook will retry; keep this page open and try again shortly.") from exc
    return result


def _relay_text_inputs(payload: dict) -> dict[str, str]:
    values: dict[str, str] = {}
    data = (payload.get("data") or {})
    stack = list(data.get("components") or [])
    while stack:
        item = stack.pop()
        nested = item.get("components") or []
        if nested:
            stack.extend(nested)
        if item.get("custom_id") is not None and item.get("value") is not None:
            values[str(item["custom_id"])] = str(item.get("value") or "")
    return values


async def _dispatch_relay_interaction(payload: dict, context: dict | None = None):
    """Replay a Wispbyte-relayed Discord interaction into discord.py's normal pipeline."""
    await bot.wait_until_ready()
    interaction_type = int(payload.get("type", 0))
    context = context or {}

    if interaction_type == 5 and (payload.get("data") or {}).get("custom_id", "").startswith("advance:create:"):
        from .bot import handle_relay_create_modal
        values = _relay_text_inputs(payload)
        await handle_relay_create_modal(interaction=_make_relay_interaction(payload), source_payload=context.get("source"), values=values)
        return

    if interaction_type == 5 and (payload.get("data") or {}).get("custom_id", "").startswith("advance:edit:"):
        from .bot import handle_relay_edit_modal
        interaction = _make_relay_interaction(payload)
        custom_id = (payload.get("data") or {}).get("custom_id", "")
        parts = custom_id.split(":")
        campaign_id = context.get("campaign_id") or (parts[2] if len(parts) > 2 else None)
        values = _relay_text_inputs(payload)
        await handle_relay_edit_modal(interaction=interaction, campaign_id=campaign_id, values=values)
        return

    interaction = _make_relay_interaction(payload)
    interaction.extras["wispbyte_relay"] = True
    # Wispbyte already sent the interaction's initial response. Existing command
    # handlers therefore need to send their result as a follow-up message.
    from .bot import RelayInteractionResponseAdapter
    interaction._cs_response = RelayInteractionResponseAdapter(interaction)

    if interaction_type in (2, 4):
        bot.tree._from_interaction(interaction)
    elif interaction_type == 3:
        inner = payload.get("data") or {}
        custom_id = inner.get("custom_id")
        component_type = inner.get("component_type")
        if custom_id and component_type is not None:
            bot._connection._view_store.dispatch_view(component_type, custom_id, interaction)
    elif interaction_type == 5:
        inner = payload.get("data") or {}
        custom_id = inner.get("custom_id")
        components = inner.get("components") or []
        resolved = inner.get("resolved") or {}
        if custom_id:
            bot._connection._view_store.dispatch_modal(custom_id, interaction, components, resolved)
    bot._connection.dispatch("interaction", interaction)


def _make_relay_interaction(payload: dict):
    """Build the same discord.Interaction object discord.py would build from the Gateway event."""
    interaction = discord.Interaction(data=payload, state=bot._connection)
    return interaction


@app.post("/internal/discord/interaction")
async def internal_discord_interaction(request: Request):
    if not WISPBYTE_RELAY_SECRET:
        raise HTTPException(503, "Wispbyte relay is not configured.")
    supplied = request.headers.get("X-AdVance-Relay-Secret", "")
    if not hmac.compare_digest(supplied, WISPBYTE_RELAY_SECRET):
        raise HTTPException(401, "Invalid relay secret.")
    packet = await request.json()
    payload = packet.get("interaction") if isinstance(packet, dict) else None
    context = packet.get("context") if isinstance(packet, dict) else {}
    if not isinstance(payload, dict):
        raise HTTPException(400, "Missing interaction payload.")
    asyncio.create_task(_dispatch_relay_interaction(payload, context), name=f"relay-interaction-{payload.get('id', 'unknown')}")
    return {"ok": True, "accepted": True}


def verify_stripe(payload:bytes,signature:str)->bool:
    if not STRIPE_WEBHOOK_SECRET: return False
    parts={}
    for item in signature.split(","):
        if "=" in item:
            k,v=item.split("=",1); parts.setdefault(k,[]).append(v)
    ts=(parts.get("t") or [""])[0]; sigs=parts.get("v1") or []
    try: timestamp=int(ts)
    except ValueError: return False
    if abs(time.time()-timestamp)>300: return False
    signed=f"{ts}.".encode()+payload
    expected=hmac.new(STRIPE_WEBHOOK_SECRET.encode(),signed,hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected,s) for s in sigs)

@app.post("/api/stripe/webhook")
async def stripe_webhook(request:Request):
    payload = await request.body()
    signature = request.headers.get("stripe-signature", "")
    if not verify_stripe(payload, signature):
        raise HTTPException(400, "Invalid Stripe signature.")
    event = json.loads(payload)
    kind = event.get("type", "")
    obj = event.get("data", {}).get("object", {})

    # Stripe can send checkout.session.completed while a delayed payment is
    # still unpaid. Fulfil only when payment_status is actually paid; also listen
    # for async_payment_succeeded so delayed methods eventually fulfil correctly.
    if kind in {"checkout.session.completed", "checkout.session.async_payment_succeeded"}:
        if obj.get("status") == "complete" and obj.get("payment_status") in {"paid", "no_payment_required"}:
            if obj.get("id"):
                await db.execute("DELETE FROM stripe_checkout_failures WHERE checkout_session_id=?", (str(obj["id"]),))
            if obj.get("mode") == "payment" and (obj.get("metadata") or {}).get("order_type") == "private_ad":
                try:
                    await _fulfill_private_paid_session(obj)
                except Exception as exc:
                    print(f"[AdVance] Stripe-confirmed Private Ad fulfillment failed; requesting webhook retry: {type(exc).__name__}: {exc}")
                    raise HTTPException(500, "Private Ad payment is confirmed but fulfillment needs retry.") from exc
            elif obj.get("mode") == "subscription":
                # Checkout return pages can be closed by the customer. Sync a
                # successful subscription directly from the webhook as well as
                # from customer.subscription.* lifecycle events.
                subscription_id = obj.get("subscription")
                if isinstance(subscription_id, dict):
                    subscription_id = subscription_id.get("id")
                metadata = obj.get("metadata") or {}
                user_id = str(metadata.get("user_id") or obj.get("client_reference_id") or "")
                plan = str(metadata.get("plan") or "")
                if subscription_id and user_id and plan:
                    try:
                        subscription = await stripe_request(f"subscriptions/{subscription_id}", {}, method="GET")
                        synced = await _sync_subscription_record(subscription, user_id, plan)
                        if not synced or synced.get("status") not in {"active", "trialing"}:
                            raise RuntimeError("Stripe subscription is not active after completed Checkout.")
                    except Exception as exc:
                        print(f"[AdVance] Paid subscription synchronization failed; requesting webhook retry: {type(exc).__name__}: {exc}")
                        raise HTTPException(500, "Subscription payment was confirmed but plan synchronization needs retry.") from exc
        # A completed but unpaid session remains pending until Stripe sends its
        # asynchronous success/failure event; return URLs do not grant access.

    if kind in {"checkout.session.async_payment_failed", "checkout.session.expired"} and obj.get("id"):
        metadata = obj.get("metadata") or {}
        checkout_user = str(metadata.get("user_id") or obj.get("client_reference_id") or "")
        checkout_mode = str(obj.get("mode") or "unknown")
        await db.execute(
            "INSERT INTO stripe_checkout_failures(checkout_session_id,discord_user_id,checkout_mode,event_type,updated_at) VALUES (?,?,?,?,?) ON CONFLICT(checkout_session_id) DO UPDATE SET discord_user_id=excluded.discord_user_id,checkout_mode=excluded.checkout_mode,event_type=excluded.event_type,updated_at=excluded.updated_at",
            (str(obj["id"]), checkout_user, checkout_mode, kind, db.now_iso()),
        )
        if metadata.get("order_type") == "private_ad":
            new_status = "payment_failed" if kind.endswith("async_payment_failed") else "expired"
            failed_order = await db.execute("SELECT id,image_urls FROM private_orders WHERE stripe_session_id=? AND campaign_id IS NULL", (obj["id"],), fetch=True)
            await db.execute(
                "UPDATE private_orders SET status=? WHERE stripe_session_id=? AND campaign_id IS NULL AND status IN ('pending','creating_checkout')",
                (new_status, obj["id"]),
            )
            if failed_order:
                try:
                    failed_images = json.loads(failed_order.get("image_urls") or "[]")
                except Exception:
                    failed_images = []
                await delete_uploaded_assets(failed_images)
                await redact_private_order_payload(int(failed_order["id"]))
        elif checkout_mode == "subscription" and kind.endswith("async_payment_failed"):
            # Persist Stripe's failed asynchronous subscription state without
            # granting entitlements. It lets the return page show a real failure
            # rather than waiting forever on an unpaid Checkout Session.
            subscription_id = obj.get("subscription")
            if isinstance(subscription_id, dict):
                subscription_id = subscription_id.get("id")
            if subscription_id:
                try:
                    subscription = await stripe_request(f"subscriptions/{subscription_id}", {}, method="GET")
                    plan = str(metadata.get("plan") or (subscription.get("metadata") or {}).get("plan") or "")
                    if checkout_user and plan:
                        await _sync_subscription_record(subscription, checkout_user, plan)
                except Exception as exc:
                    # The signed failed Checkout event is still stored above;
                    # confirmation can show failure even if Stripe's subscription
                    # lookup is temporarily unavailable.
                    print(f"[AdVance] Failed async subscription payment sync deferred: {type(exc).__name__}: {exc}")

    if kind.startswith("customer.subscription"):
        metadata = obj.get("metadata") or {}
        user_id = metadata.get("user_id")
        plan = metadata.get("plan")
        if not user_id and obj.get("id"):
            existing = await db.execute("SELECT discord_user_id,plan FROM subscriptions WHERE stripe_subscription_id=?", (obj["id"],), fetch=True)
            if existing:
                user_id = existing.get("discord_user_id")
                plan = plan or existing.get("plan")
        synced = await _sync_subscription_record(obj, str(user_id) if user_id else None, str(plan) if plan else None)
        if synced and synced["status"] in {"active", "trialing"}:
            print(f"[AdVance] Stripe subscription confirmed: user={synced['user_id']} plan={synced['plan']} status={synced['status']}")
        elif synced:
            print(f"[AdVance] Stripe subscription has no active entitlements: user={synced['user_id']} status={synced['status']}")
    return {"ok": True, "status": "processed"}

@app.get("/go/{campaign_id}")
async def go(campaign_id:int):
    campaign=await db.execute("SELECT invite_url FROM campaigns WHERE id=?",(campaign_id,),fetch=True)
    if not campaign: raise HTTPException(404,"Campaign not found.")
    placement=await db.execute("SELECT id FROM placements WHERE campaign_id=? AND removed_at IS NULL ORDER BY id DESC LIMIT 1",(campaign_id,),fetch=True)
    if placement: await db.execute("UPDATE placements SET clicks=clicks+1 WHERE id=?",(placement["id"],))
    return RedirectResponse(campaign["invite_url"],status_code=302)

from fastapi.staticfiles import StaticFiles
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

if SERVE_FRONTEND:
    frontend_dir=Path(__file__).resolve().parents[2]/"website"
    if frontend_dir.exists(): app.mount("/",StaticFiles(directory=str(frontend_dir),html=True),name="website")
    else: print(f"[AdVance] SERVE_FRONTEND=1 but frontend directory was not found: {frontend_dir}")
