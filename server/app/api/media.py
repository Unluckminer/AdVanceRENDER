import uuid, logging
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from .. import database as db
from ..config import SUPABASE_URL, SUPABASE_SERVICE_KEY, SUPABASE_BUCKET, PLANS
from ..services.ads import cooldown_remaining
from ..security import current_user

log = logging.getLogger("advance.media")
router = APIRouter(prefix="/api/media")
MAX_BYTES, MAX_PER_USER = 5 * 1024 * 1024, 30
MIME = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}

def sniff(b: bytes):
    if b[:8] == b"\x89PNG\r\n\x1a\n": return "png"
    if b[:3] == b"\xff\xd8\xff": return "jpg"
    if b[:6] in (b"GIF87a", b"GIF89a"): return "gif"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP": return "webp"

def _h(): return {"Authorization": f"Bearer {SUPABASE_SERVICE_KEY}", "apikey": SUPABASE_SERVICE_KEY}

async def store_media(uid: int, data: bytes) -> str:
    """Store validated image bytes in the account's private media namespace."""
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        raise ValueError("storage_not_configured")
    if not data:
        raise ValueError("empty_file")
    if len(data) > MAX_BYTES:
        raise ValueError("file_too_large")
    ext = sniff(data)
    if not ext:
        raise ValueError("unsupported_type")
    if await db.pool.fetchval("SELECT count(*) FROM media WHERE owner_id=$1", uid) >= MAX_PER_USER:
        raise ValueError("media_quota")
    path = f"{uid}/{uuid.uuid4().hex}.{ext}"
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(
            f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{path}",
            content=data,
            headers={**_h(), "Content-Type": MIME[ext]},
        )
    if r.status_code >= 300:
        log.error("storage upload failed %s %s", r.status_code, r.text[:200])
        raise ValueError("storage_error")
    url = f"{SUPABASE_URL}/storage/v1/object/public/{SUPABASE_BUCKET}/{path}"
    try:
        await db.pool.execute(
            "INSERT INTO media(owner_id,path,url,size) VALUES($1,$2,$3,$4)",
            uid, path, url, len(data),
        )
    except Exception:
        # Avoid leaving an object behind when the database insert fails.
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                await c.delete(f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{path}", headers=_h())
        except Exception:
            log.exception("orphaned storage object cleanup failed for %s", path)
        raise
    return url

@router.post("")
async def upload(request: Request, purpose: str = "network-ad", u=Depends(current_user)):
    if purpose not in ("network-ad", "private-ad"):
        raise HTTPException(400, "Unknown upload purpose.")
    if purpose == "private-ad" and "private_ads" not in PLANS[u["plan"]]["features"]:
        raise HTTPException(403, "plan_feature_private_ads")
    # Match the publish cooldown at upload time too. Private Ads are dashboard-only
    # and have a separate workflow, so they do not consume network push cooldown.
    if purpose == "network-ad":
        remaining = await cooldown_remaining(u["discord_id"], u["plan"])
        if remaining > 0:
            raise HTTPException(429, f"cooldown:{remaining}")
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > MAX_BYTES:
        raise HTTPException(413, "file_too_large")
    chunks = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_BYTES:
            raise HTTPException(413, "file_too_large")
        chunks.append(chunk)
    data = b"".join(chunks)
    try:
        url = await store_media(u["discord_id"], data)
    except ValueError as exc:
        raise HTTPException(413 if str(exc) == "file_too_large" else 422, str(exc))
    return {"url": url}

async def cleanup(uid: int, urls):
    """Loescht hochgeladene Bilder, die von keiner Anzeige mehr genutzt werden."""
    for url in urls or []:
        try:
            row = await db.pool.fetchrow("SELECT id,path FROM media WHERE owner_id=$1 AND url=$2", uid, url)
            if not row or await db.pool.fetchval("SELECT 1 FROM ads WHERE images @> $1::jsonb LIMIT 1", [url]): continue
            async with httpx.AsyncClient(timeout=15) as c:
                await c.delete(f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{row['path']}", headers=_h())
            await db.pool.execute("DELETE FROM media WHERE id=$1", row["id"])
        except Exception: log.exception("media cleanup failed")


@router.delete("")
async def delete_unattached_media(url: str, u=Depends(current_user)):
    """Delete one owned upload only when no saved ad references it."""
    row = await db.pool.fetchrow(
        "SELECT id,path FROM media WHERE owner_id=$1 AND url=$2",
        u["discord_id"], url,
    )
    if not row:
        return {"ok": True, "deleted": False}
    used = await db.pool.fetchval(
        "SELECT 1 FROM ads WHERE owner_id=$1 AND images @> $2::jsonb LIMIT 1",
        u["discord_id"], [url],
    )
    if used:
        raise HTTPException(409, "media_in_use")
    async with httpx.AsyncClient(timeout=15) as c:
        response = await c.delete(
            f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{row['path']}",
            headers=_h(),
        )
    if response.status_code >= 300 and response.status_code != 404:
        log.error("storage delete failed %s %s", response.status_code, response.text[:200])
        raise HTTPException(502, "storage_delete_failed")
    await db.pool.execute("DELETE FROM media WHERE id=$1", row["id"])
    return {"ok": True, "deleted": True}


async def cleanup_orphans(limit: int = 25) -> int:
    """Remove abandoned uploads older than 24h that are not referenced by an ad."""
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        return 0
    rows = await db.pool.fetch(
        """SELECT m.id,m.path FROM media m
           WHERE m.created_at < now()-interval '24 hours'
             AND NOT EXISTS (SELECT 1 FROM ads a WHERE a.images @> jsonb_build_array(m.url))
           ORDER BY m.created_at LIMIT $1""",
        max(1, min(int(limit), 100)),
    )
    deleted = 0
    for row in rows:
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                response = await c.delete(
                    f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{row['path']}",
                    headers=_h(),
                )
            if response.status_code >= 300 and response.status_code != 404:
                log.error("orphan cleanup failed %s %s", response.status_code, response.text[:200])
                continue
            await db.pool.execute("DELETE FROM media WHERE id=$1", row["id"])
            deleted += 1
        except Exception:
            log.exception("orphan cleanup failed for media id %s", row["id"])
    return deleted
