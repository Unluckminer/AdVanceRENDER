import hashlib, hmac, secrets, time, collections
from datetime import datetime, timedelta, timezone
import httpx
from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from . import database as db
from .config import SESSION_SECRET, SESSION_TTL_DAYS, TURNSTILE_SECRET_KEY, ADMIN_IDS

import logging
log = logging.getLogger("advance.security")
COOKIE = "adv_session"

def client_ip(request: Request) -> str:
    return request.headers.get("x-advance-ip") or request.headers.get("cf-connecting-ip") or (request.headers.get("x-forwarded-for", "").split(",")[0].strip()) or (request.client.host if request.client else "?")

def _hash(token: str) -> str:
    return hmac.new(SESSION_SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()

async def create_session(user_id: int):
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    exp = datetime.now(timezone.utc) + timedelta(days=SESSION_TTL_DAYS)
    await db.pool.execute("INSERT INTO sessions(token_hash,user_id,csrf,expires_at) VALUES($1,$2,$3,$4)", _hash(token), user_id, csrf, exp)
    return token

async def current_user(request: Request):
    token = request.cookies.get(COOKIE)
    if not token: raise HTTPException(401, "not_authenticated")
    row = await db.pool.fetchrow("""SELECT s.token_hash, s.csrf, s.last_seen, u.* FROM sessions s JOIN users u ON u.discord_id=s.user_id
                                    WHERE s.token_hash=$1 AND s.expires_at>now()""", _hash(token))
    if not row: raise HTTPException(401, "session_expired")
    if row["banned"]: raise HTTPException(403, "account_banned")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if not hmac.compare_digest(request.headers.get("x-csrf-token", ""), row["csrf"]): raise HTTPException(403, "csrf_failed")
    if (datetime.now(timezone.utc) - row["last_seen"]).total_seconds() > 60:
        await db.pool.execute("UPDATE sessions SET last_seen=now() WHERE token_hash=$1", row["token_hash"])
    return dict(row)

async def require_admin(request: Request):
    u = await current_user(request)
    if u["discord_id"] not in ADMIN_IDS: raise HTTPException(403, "admin_only")
    return u

async def verify_turnstile(token: str, ip: str) -> bool:
    if not token: return False
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.post("https://challenges.cloudflare.com/turnstile/v0/siteverify", data={"secret": TURNSTILE_SECRET_KEY, "response": token, "remoteip": ip})
        d = r.json()
        if not d.get("success"): log.warning("Turnstile abgelehnt: %s", d.get("error-codes"))
        return bool(d.get("success"))
    except Exception as e:
        log.warning("Turnstile-Pruefung nicht erreichbar: %s", e)
        return False

class RateLimit(BaseHTTPMiddleware):
    """Einfaches Sliding-Window-Limit pro IP (gilt fuer 1 Instanz)."""
    hits = collections.defaultdict(collections.deque)
    async def dispatch(self, request, call_next):
        p = request.url.path
        if p.startswith("/api/billing/webhook") or p in ("/health", "/ready"): return await call_next(request)
        limit = 20 if p.startswith("/auth") else 120
        k, now = (client_ip(request), p.startswith("/auth")), time.time()
        q = self.hits[k]
        while q and q[0] < now - 60: q.popleft()
        if len(q) >= limit: return JSONResponse({"detail": "rate_limited"}, status_code=429)
        q.append(now)
        if len(self.hits) > 20000: self.hits.clear()
        return await call_next(request)
