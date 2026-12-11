import uuid, logging
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from .. import database as db
from ..config import SUPABASE_URL, SUPABASE_SERVICE_KEY, SUPABASE_BUCKET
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

@router.post("")
async def upload(request: Request, u=Depends(current_user)):
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY: raise HTTPException(503, "storage_not_configured")
    if int(request.headers.get("content-length") or 0) > MAX_BYTES: raise HTTPException(413, "file_too_large")
    data = await request.body()
    if not data: raise HTTPException(422, "empty_file")
    if len(data) > MAX_BYTES: raise HTTPException(413, "file_too_large")
    ext = sniff(data)
    if not ext: raise HTTPException(422, "unsupported_type")
    if await db.pool.fetchval("SELECT count(*) FROM media WHERE owner_id=$1", u["discord_id"]) >= MAX_PER_USER: raise HTTPException(403, "media_quota")
    path = f"{u['discord_id']}/{uuid.uuid4().hex}.{ext}"  # sicherer, serverseitig erzeugter Dateiname
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{path}", content=data, headers={**_h(), "Content-Type": MIME[ext]})
    if r.status_code >= 300:
        log.error("storage upload failed %s %s", r.status_code, r.text[:200]); raise HTTPException(502, "storage_error")
    url = f"{SUPABASE_URL}/storage/v1/object/public/{SUPABASE_BUCKET}/{path}"
    await db.pool.execute("INSERT INTO media(owner_id,path,url,size) VALUES($1,$2,$3,$4)", u["discord_id"], path, url, len(data))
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
