import secrets
from urllib.parse import urlencode
import httpx
from fastapi import APIRouter, Request, HTTPException, Depends
from fastapi.responses import RedirectResponse, JSONResponse
from .. import database as db
from ..config import *
from ..security import COOKIE, create_session, current_user, verify_turnstile, client_ip, _hash
from ..utils import ser

router = APIRouter()
D = "https://discord.com/api/v10"
# Callback immer auf der Website-Domain (Cookie-Domain muss zum Login-Start passen), egal was DISCORD_REDIRECT_URI sagt
CALLBACK = (FRONTEND_URL + "/auth/callback") if FRONTEND_URL else REDIRECT_URI
def fail(code): return RedirectResponse(f"{FRONTEND_URL}/?error={code}")
COOKIE_OPTS = dict(httponly=True, secure=True, samesite="none", path="/")

@router.get("/auth/login")
async def login(request: Request, cf: str = ""):
    if TURNSTILE_SECRET_KEY and not await verify_turnstile(cf, client_ip(request)):
        return fail("turnstile_failed")
    state = secrets.token_urlsafe(24)
    url = "https://discord.com/oauth2/authorize?" + urlencode({"client_id": CLIENT_ID, "redirect_uri": CALLBACK, "response_type": "code", "scope": "identify guilds", "state": state, "prompt": "none"})
    r = RedirectResponse(url); r.set_cookie("adv_state", state, max_age=600, **COOKIE_OPTS); return r

@router.get("/auth/callback")
async def callback(request: Request, code: str = "", state: str = "", error: str = ""):
    if error: return fail("login_cancelled")
    if not code or not state or state != request.cookies.get("adv_state"): return fail("invalid_state")
    async with httpx.AsyncClient(timeout=10) as c:
        t = await c.post(f"{D}/oauth2/token", data={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET, "grant_type": "authorization_code", "code": code, "redirect_uri": CALLBACK})
        if t.status_code != 200: return fail("oauth_failed")
        h = {"Authorization": "Bearer " + t.json()["access_token"]}
        me = (await c.get(f"{D}/users/@me", headers=h)).json()
        guilds = (await c.get(f"{D}/users/@me/guilds", headers=h)).json()
    uid = int(me["id"])
    async with db.pool.acquire() as con, con.transaction():
        await con.execute("""INSERT INTO users(discord_id,username,avatar) VALUES($1,$2,$3)
            ON CONFLICT (discord_id) DO UPDATE SET username=$2, avatar=$3""", uid, me.get("global_name") or me["username"], me.get("avatar"))
        await con.execute("DELETE FROM user_guilds WHERE user_id=$1", uid)
        for g in guilds if isinstance(guilds, list) else []:
            perms = int(g.get("permissions", 0))
            await con.execute("INSERT INTO user_guilds(user_id,guild_id,can_manage) VALUES($1,$2,$3) ON CONFLICT DO NOTHING", uid, int(g["id"]), bool(g.get("owner")) or bool(perms & 0x8) or bool(perms & 0x20))
    if await db.pool.fetchval("SELECT banned FROM users WHERE discord_id=$1", uid): return fail("account_banned")
    token = await create_session(uid)
    r = RedirectResponse(f"{FRONTEND_URL}/dashboard")
    r.set_cookie(COOKIE, token, max_age=SESSION_TTL_DAYS * 86400, **COOKIE_OPTS); r.delete_cookie("adv_state", path="/")
    return r

@router.get("/api/me")
async def me(u=Depends(current_user)):
    d = ser(u); d["csrf"] = u["csrf"]; d["is_admin"] = u["discord_id"] in ADMIN_IDS
    d["plan_info"] = PLANS[u["plan"]]
    return d

@router.post("/api/logout")
async def logout(u=Depends(current_user)):
    await db.pool.execute("DELETE FROM sessions WHERE token_hash=$1", u["token_hash"])
    r = JSONResponse({"ok": True}); r.delete_cookie(COOKIE, path="/"); return r

@router.get("/api/config")
async def public_config():
    return {"turnstile_site_key": TURNSTILE_SITE_KEY, "invite_url": BOT_INVITE_URL, "min_members": MIN_MEMBERS, "plans": PLANS}
