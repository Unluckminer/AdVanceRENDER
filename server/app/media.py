"""Lifecycle helpers for advertiser-uploaded images.

Ordinary ads rely on Discord's already-published attachment CDN after their
first successful publish. Only MAX AutoPublish retains the original source
bytes in PostgreSQL. Private-ad checkout uploads are temporary until Stripe's
asynchronous fulfillment has finished.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from . import db

_UPLOAD_NAME = re.compile(r"^[a-f0-9]{32}\.(?:png|jpg|webp|gif)$")


def uploaded_filenames(urls) -> list[str]:
    if isinstance(urls, str):
        try:
            urls = json.loads(urls or "[]")
        except (TypeError, ValueError):
            urls = []
    found: list[str] = []
    for value in urls or []:
        try:
            name = Path(urlsplit(str(value)).path).name
        except Exception:
            continue
        if _UPLOAD_NAME.fullmatch(name) and name not in found:
            found.append(name)
    return found


def _upload_dirs() -> list[Path]:
    configured = os.getenv("UPLOAD_DIR", "").strip()
    candidates = [Path(configured)] if configured else []
    candidates.extend([Path("/var/data/advance-uploads"), Path("data/uploads"), Path("/tmp/advance-uploads")])
    # Do not create directories while cleaning; only inspect existing locations.
    return [path for path in candidates if path.exists() and path.is_dir()]


async def delete_uploaded_assets(urls) -> int:
    """Delete AdVance-owned upload blobs and local temp copies for these URLs."""
    names = uploaded_filenames(urls)
    for name in names:
        await db.execute("DELETE FROM uploaded_images WHERE filename=?", (name,))
        for directory in _upload_dirs():
            try:
                (directory / name).unlink(missing_ok=True)
            except OSError:
                pass
    return len(names)


async def retain_max_autopublish_assets(urls) -> int:
    """Keep source bytes only for an active MAX AutoPublish campaign."""
    names = uploaded_filenames(urls)
    for name in names:
        await db.execute(
            "UPDATE uploaded_images SET retention_reason='max_autopublish',expires_at=NULL WHERE filename=?",
            (name,),
        )
    return len(names)


async def finalize_campaign_media(campaign: dict, posted) -> None:
    """After first publish, switch non-auto ads to Discord-hosted image URLs.

    Discord attachments are already uploaded with each ad message, so AdVance
    does not need to keep duplicate binary copies in its own database/storage.
    """
    raw_urls = campaign.get("image_urls") or "[]"
    try:
        old_urls = json.loads(raw_urls) if isinstance(raw_urls, str) else list(raw_urls)
    except Exception:
        old_urls = []
    if not old_urls and campaign.get("image_url"):
        old_urls = [campaign["image_url"]]

    if str(campaign.get("plan") or "").lower() == "max" and bool(campaign.get("auto_publish")):
        await retain_max_autopublish_assets(old_urls)
        return

    discord_urls: list[str] = []
    if posted:
        first_message = posted[0][2]
        for attachment in getattr(first_message, "attachments", []) or []:
            filename = str(getattr(attachment, "filename", "") or "")
            url = str(getattr(attachment, "url", "") or "")
            if filename.startswith("ad-gallery-") and url.startswith("https://") and url not in discord_urls:
                discord_urls.append(url)

    campaign_id = int(campaign["id"])
    await db.execute(
        "UPDATE campaigns SET image_url=?,image_urls=? WHERE id=?",
        (discord_urls[0] if discord_urls else None, json.dumps(discord_urls), campaign_id),
    )
    await delete_uploaded_assets(old_urls)


async def cleanup_campaign_media(campaign: dict) -> None:
    """Remove source media when a campaign is stopped/deleted."""
    urls = campaign.get("image_urls") or "[]"
    try:
        parsed = json.loads(urls) if isinstance(urls, str) else list(urls)
    except Exception:
        parsed = []
    if not parsed and campaign.get("image_url"):
        parsed = [campaign["image_url"]]
    await delete_uploaded_assets(parsed)
    await db.execute(
        "UPDATE campaigns SET image_url=NULL,image_urls='[]',auto_publish=0 WHERE id=?",
        (int(campaign["id"]),),
    )


async def redact_private_order_payload(order_id: int) -> None:
    """Keep payment/audit identifiers, but discard the fulfilled ad's creative."""
    await db.execute(
        """UPDATE private_orders SET image_urls='[]',accent_color=NULL,button_color='#635BFF',
           cta_label=NULL,cta_url=NULL,visit_server_url=NULL,add_friend_url=NULL,
           auto_publish=0,ad_layout='classic',text_scale=1.0,bold_words='[]',italic_words='[]',
           creative_layout='{}',server_invite_url=NULL,badge=NULL,title=NULL,description=NULL
           WHERE id=?""",
        (int(order_id),),
    )
