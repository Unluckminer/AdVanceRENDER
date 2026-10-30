from __future__ import annotations

import math
import asyncio
import ipaddress
import re
import json
import random
from io import BytesIO
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import discord

from . import db
from .media import cleanup_campaign_media, delete_uploaded_assets, finalize_campaign_media
from .config import (
    AD_COOLDOWN_MINUTES,
    ADS_PER_SERVER_PER_DAY,
    DAILY_PUSH_LIMITS,
    DIAMOND_MAX_REACH_MULTIPLIER,
    FREE_MAX_REACH_MULTIPLIER,
    GOLD_MAX_REACH_MULTIPLIER,
    MAX_PLACEMENTS,
    MIN_MEMBERS,
    MAX_MAX_REACH_MULTIPLIER,
)

INVITE_RE = re.compile(r"^https?://(?:www\.)?(?:discord\.gg|discord\.com/invite)/[A-Za-z0-9_-]+$")
PLAN_ALLOWANCE = {"free": 0, "gold": 2, "diamond": 5, "max": 5}
PLAN_MULTIPLIER = {
    "free": FREE_MAX_REACH_MULTIPLIER,
    "gold": GOLD_MAX_REACH_MULTIPLIER,
    "diamond": DIAMOND_MAX_REACH_MULTIPLIER,
    "max": MAX_MAX_REACH_MULTIPLIER,
}
MANUAL_PUSH_COOLDOWN_MINUTES = {"free": 180, "gold": 120, "diamond": 90, "max": 60}


CREATIVE_LAYOUT_DEFAULTS = {
    "avatar": {"x": 3.3, "y": 3.3, "w": 4.4, "h": 8.0, "visible": True, "font_scale": 1.0},
    "advertiser": {"x": 8.6, "y": 4.2, "w": 62.0, "h": 6.0, "visible": True, "font_scale": 1.0},
    "tier_badge": {"x": 88.0, "y": 4.4, "w": 8.5, "h": 5.8, "visible": True, "font_scale": 1.0},
    "custom_badge": {"x": 73.0, "y": 4.4, "w": 13.5, "h": 5.8, "visible": True, "font_scale": 1.0},
    "accent_line": {"x": 3.3, "y": 12.7, "w": 16.0, "h": 1.1, "visible": True, "font_scale": 1.0},
    "images": {"x": 3.3, "y": 16.1, "w": 39.9, "h": 69.0, "visible": True, "font_scale": 1.0},
    "title": {"x": 47.0, "y": 17.0, "w": 49.0, "h": 20.0, "visible": True, "font_scale": 1.0},
    "description": {"x": 47.0, "y": 38.0, "w": 49.0, "h": 46.0, "visible": True, "font_scale": 1.0},
    "reach": {"x": 3.3, "y": 91.0, "w": 48.0, "h": 5.0, "visible": True, "font_scale": 1.0},
    "watermark": {"x": 61.0, "y": 91.0, "w": 35.5, "h": 5.0, "visible": True, "font_scale": 1.0},
    # Kept only for compatibility with older saved layouts; the decorative
    # in-art CTA was removed. Real action buttons are rendered below the poster.
    "cta_art": {"x": 5.0, "y": 76.0, "w": 36.5, "h": 7.0, "visible": False, "font_scale": 1.0},
}
CREATIVE_LAYOUT_LABELS = {
    "avatar": "Discord avatar", "advertiser": "Name", "tier_badge": "Plan badge",
    "custom_badge": "Custom badge", "accent_line": "Accent line", "images": "Image gallery",
    "title": "Headline", "description": "Ad text", "reach": "Reach label",
    "watermark": "Free-plan watermark",
}

def default_creative_layout(layout_preset: str | None = None) -> dict:
    result = json.loads(json.dumps(CREATIVE_LAYOUT_DEFAULTS))
    preset = str(layout_preset or "classic").lower()
    if preset == "split":
        result["images"].update({"x": 3.3, "y": 16.0, "w": 93.4, "h": 39.0})
        result["title"].update({"x": 3.3, "y": 57.0, "w": 93.4, "h": 12.0})
        result["description"].update({"x": 3.3, "y": 70.0, "w": 93.4, "h": 17.0})
        result["cta_art"].update({"x": 72.0, "y": 42.0, "w": 21.0, "h": 8.0})
    elif preset == "editorial":
        result["images"].update({"x": 62.0, "y": 17.0, "w": 34.0, "h": 69.0})
        result["title"].update({"x": 3.3, "y": 19.0, "w": 55.0, "h": 25.0})
        result["description"].update({"x": 3.3, "y": 47.0, "w": 55.0, "h": 37.0})
        result["cta_art"].update({"x": 64.0, "y": 76.0, "w": 30.0, "h": 7.0})
    return result

def normalize_creative_layout(value, plan: str = "free", layout_preset: str | None = None, *, reject_locked: bool = True) -> dict:
    """Normalize a percentage-based drag layout. Only Diamond/MAX may customize positions, per-element font sizes and visibility."""
    defaults = default_creative_layout(layout_preset)
    if value is None or value == {} or value == "":
        return defaults
    if isinstance(value, str):
        try: value = json.loads(value)
        except (ValueError, TypeError): raise ValueError("Creative layout must be valid JSON.")
    if not isinstance(value, dict):
        raise ValueError("Creative layout must be an object of element settings.")
    clean = json.loads(json.dumps(defaults))
    for key, raw in value.items():
        if key not in defaults or not isinstance(raw, dict):
            continue
        item = clean[key]
        for axis in ("x", "y", "w", "h"):
            if axis in raw:
                try: number = float(raw[axis])
                except (TypeError, ValueError): raise ValueError(f"Creative layout value {key}.{axis} must be numeric.")
                if not math.isfinite(number): raise ValueError(f"Creative layout value {key}.{axis} must be finite.")
                low = 2.0 if axis == "w" else 0.5 if axis == "h" else 0.0
                high = 100.0 if axis in {"w", "h"} else 100.0
                item[axis] = max(low, min(high, number))
        item["x"] = min(item["x"], 100.0 - item["w"])
        item["y"] = min(item["y"], 100.0 - item["h"])
        if "visible" in raw:
            item["visible"] = bool(raw["visible"])
        if "font_scale" in raw:
            try: font_scale = float(raw["font_scale"])
            except (TypeError, ValueError): raise ValueError(f"Creative layout value {key}.font_scale must be numeric.")
            if not math.isfinite(font_scale): raise ValueError(f"Creative layout value {key}.font_scale must be finite.")
            item["font_scale"] = max(0.5, min(2.0, font_scale))
    customized = any(
        abs(float(clean[k][axis]) - float(defaults[k][axis])) > 0.01
        for k in defaults for axis in ("x", "y", "w", "h")
    ) or any(bool(clean[k]["visible"]) != bool(defaults[k]["visible"]) for k in defaults) or any(abs(float(clean[k].get("font_scale",1.0))-float(defaults[k].get("font_scale",1.0))) > 0.01 for k in defaults)
    if customized and str(plan).lower() not in {"diamond", "max"} and reject_locked:
        raise ValueError("Free element positioning, per-element font sizing and visibility require Diamond or MAX. Gold includes custom branding, bold keywords and basic overall text sizing.")
    return clean

def creative_layout_is_custom(value) -> bool:
    try:
        layout = json.loads(value) if isinstance(value, str) else value
    except Exception:
        return False
    if not isinstance(layout, dict) or not layout:
        return False
    defaults = default_creative_layout()
    for key, item in layout.items():
        if key not in defaults or not isinstance(item, dict): continue
        for axis in ("x", "y", "w", "h"):
            if axis in item and abs(float(item[axis]) - float(defaults[key][axis])) > 0.01: return True
        if "visible" in item and bool(item["visible"]) != bool(defaults[key]["visible"]): return True
        if "font_scale" in item and abs(float(item["font_scale"])-float(defaults[key].get("font_scale",1.0))) > 0.01: return True
    return False

def creative_element_visible(campaign: dict, element: str, default: bool = True) -> bool:
    try:
        value = campaign.get("creative_layout") or "{}"
        layout = json.loads(value) if isinstance(value, str) else value
        return bool(layout.get(element, {}).get("visible", default)) if isinstance(layout, dict) else default
    except Exception:
        return default


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def is_valid_invite(value: str) -> bool:
    return bool(INVITE_RE.match(value.strip()))


def is_valid_http_url(value: str) -> bool:
    """Validate public HTTP(S) URLs and reject common SSRF/local-network targets."""
    try:
        parsed = urlparse(str(value or "").strip())
        host = (parsed.hostname or "").rstrip(".").lower()
        if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
            return False
        if host in {"localhost", "metadata.google.internal"} or host.endswith((".localhost", ".local", ".internal", ".test", ".invalid")):
            return False
        # Single-label hostnames are normally local service names, not public sites.
        if "." not in host and not (host.startswith("[") and ":" in host):
            return False
        try:
            address = ipaddress.ip_address(host)
            if not address.is_global:
                return False
        except ValueError:
            # Hostnames containing malformed numeric-IP forms are rejected by the
            # URL parser in normal cases; HTTPS redirects are disabled for downloads.
            if any(ord(ch) < 33 for ch in host):
                return False
        return True
    except Exception:
        return False


def is_manager(member: discord.Member) -> bool:
    p = member.guild_permissions
    return member.id == member.guild.owner_id or p.administrator or p.manage_guild


def is_ad_admin(member: discord.Member, configured_role_id: str | None) -> bool:
    # Match the setup permissions on both Discord and the website. Server
    # managers may create ads too; the configured role is the extra delegation
    # path for non-managers.
    if is_manager(member):
        return True
    if not configured_role_id:
        return False
    return any(str(role.id) == str(configured_role_id) for role in member.roles)


def is_eligible_guild(guild: discord.Guild) -> bool:
    return (guild.member_count or 0) >= MIN_MEMBERS


BOT_CHANNEL_REQUIREMENTS = (
    ("view_channel", "View Channel"),
    ("send_messages", "Send Messages"),
    ("attach_files", "Attach Files"),
    ("embed_links", "Embed Links"),
    ("create_instant_invite", "Create Invite"),
)


def channel_readiness(guild: discord.Guild, channel: discord.TextChannel | None) -> dict:
    """Return exact, user-facing readiness information for an AdVance ad channel."""
    if channel is None or not isinstance(channel, discord.TextChannel):
        return {
            "ready": False,
            "channel_exists": False,
            "publicly_visible": False,
            "missing_bot_permissions": [label for _, label in BOT_CHANNEL_REQUIREMENTS],
            "missing_bot_permission_keys": [key for key, _ in BOT_CHANNEL_REQUIREMENTS],
            "problems": ["The configured ad channel no longer exists."],
        }

    bot_member = guild.me
    if bot_member is None:
        return {
            "ready": False,
            "channel_exists": True,
            "publicly_visible": False,
            "missing_bot_permissions": [label for _, label in BOT_CHANNEL_REQUIREMENTS],
            "missing_bot_permission_keys": [key for key, _ in BOT_CHANNEL_REQUIREMENTS],
            "problems": ["AdVance could not resolve its own bot membership."],
        }

    bot_perms = channel.permissions_for(bot_member)
    everyone_perms = channel.permissions_for(guild.default_role)
    missing = [(key, label) for key, label in BOT_CHANNEL_REQUIREMENTS if not getattr(bot_perms, key, False)]
    problems = []
    if not everyone_perms.view_channel:
        problems.append("The ad channel is not visible to @everyone.")
    if missing:
        problems.append("The bot is missing: " + ", ".join(label for _, label in missing) + ".")

    return {
        "ready": not missing and everyone_perms.view_channel,
        "channel_exists": True,
        "publicly_visible": bool(everyone_perms.view_channel),
        "missing_bot_permissions": [label for _, label in missing],
        "missing_bot_permission_keys": [key for key, _ in missing],
        "problems": problems,
    }


def format_channel_readiness_error(guild: discord.Guild, channel: discord.TextChannel | None) -> str:
    info = channel_readiness(guild, channel)
    if not info["channel_exists"]:
        return "❌ The configured ad channel no longer exists. Choose a new channel with `/ad-adchannel #channel`."
    if info["ready"]:
        return ""
    lines = ["❌ The ad channel is not ready yet."]
    if not info["publicly_visible"]:
        lines.append("• **@everyone must have View Channel enabled.** Open the channel permissions and make the ad channel publicly visible.")
    if info["missing_bot_permissions"]:
        lines.append("• **AdVance is missing:** " + ", ".join(info["missing_bot_permissions"]) + ". Grant these permissions in the ad channel or through a suitable role.")
    return "\n".join(lines)


async def upsert_guild(guild: discord.Guild) -> None:
    row = await db.execute("SELECT id FROM guilds WHERE id=?", (str(guild.id),), fetch=True)
    if row:
        await db.execute(
            "UPDATE guilds SET name=?, member_count=?, owner_id=?, updated_at=? WHERE id=?",
            (guild.name, guild.member_count or 0, str(guild.owner_id), db.now_iso(), str(guild.id)),
        )
    else:
        await db.execute(
            "INSERT INTO guilds (id,name,member_count,owner_id,created_at,updated_at) VALUES (?,?,?,?,?,?)",
            (str(guild.id), guild.name, guild.member_count or 0, str(guild.owner_id), db.now_iso(), db.now_iso()),
        )


async def configure_channel(guild: discord.Guild, channel: discord.TextChannel) -> dict:
    await upsert_guild(guild)
    if not isinstance(channel, discord.TextChannel):
        raise ValueError("Choose a normal text channel.")
    # Save the channel even when a permission check is still failing. This makes
    # the website setup non-circular: users can select the channel first, see the
    # exact missing permission, fix it in Discord, and re-run the live check.
    await db.execute(
        "UPDATE guilds SET ad_channel_id=?, ad_channel_name=?, enabled=1, member_count=?, name=?, updated_at=? WHERE id=?",
        (str(channel.id), channel.name, guild.member_count or 0, guild.name, db.now_iso(), str(guild.id)),
    )
    return await db.execute("SELECT * FROM guilds WHERE id=?", (str(guild.id),), fetch=True)


async def configure_admin_role(guild: discord.Guild, role: discord.Role) -> dict:
    if role.is_default() or role.managed:
        raise ValueError("Choose a normal server role, not @everyone or a managed integration role.")
    await upsert_guild(guild)
    await db.execute(
        "UPDATE guilds SET admin_role_id=?, admin_role_name=?, updated_at=? WHERE id=?",
        (str(role.id), role.name, db.now_iso(), str(guild.id)),
    )
    return await db.execute("SELECT * FROM guilds WHERE id=?", (str(guild.id),), fetch=True)


async def ensure_server_invite(guild: discord.Guild, channel: discord.TextChannel) -> str:
    row = await db.execute("SELECT invite_url FROM guilds WHERE id=?", (str(guild.id),), fetch=True)
    if row and is_valid_invite(row.get("invite_url") or ""):
        return row["invite_url"]
    invite = await channel.create_invite(max_age=0, max_uses=0, unique=False, reason="AdVance server campaign invite")
    await db.execute("UPDATE guilds SET invite_url=?, updated_at=? WHERE id=?", (str(invite.url), db.now_iso(), str(guild.id)))
    return str(invite.url)


async def get_user_plan(user_id: str) -> str:
    sub = await db.execute("SELECT plan,status,current_period_end FROM subscriptions WHERE discord_user_id=?", (str(user_id),), fetch=True)
    if not sub:
        return "free"
    if sub["status"] not in {"active", "trialing"}:
        return "free"
    period = sub.get("current_period_end")
    if period:
        try:
            period_dt = datetime.fromisoformat(period)
            if period_dt.tzinfo is None:
                period_dt = period_dt.replace(tzinfo=timezone.utc)
            if period_dt < utc_now():
                return "free"
        except (ValueError, TypeError):
            return "free"
    plan = (sub.get("plan") or "free").lower()
    return plan if plan in {"free", "gold", "diamond", "max"} else "free"


async def ensure_user_not_suspended(user_id: str | None) -> None:
    """Enforce timed suspensions for campaign actions, including legacy records."""
    if not user_id:
        return
    suspension = await db.execute("SELECT reason,expires_at FROM user_bans WHERE discord_user_id=? AND active=1", (str(user_id),), fetch=True)
    if not suspension:
        return
    expires_at = suspension.get("expires_at")
    if expires_at:
        try:
            expiry = datetime.fromisoformat(str(expires_at))
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if expiry <= utc_now():
                await db.execute("UPDATE user_bans SET active=0,updated_at=? WHERE discord_user_id=?", (db.now_iso(), str(user_id)))
                return
        except (ValueError, TypeError):
            # A legacy or malformed expiry is treated as an active restriction
            # until an admin explicitly reviews it.
            pass
    reason = str(suspension.get("reason") or "AdVance account suspended.").strip()
    until_text = f" until {expires_at}" if expires_at else " indefinitely"
    raise ValueError(f"Your AdVance account is suspended{until_text}. Reason: {reason}. Contact AdVance support if you believe this is a mistake.")


async def create_campaign(
    *,
    user_id: str,
    guild: discord.Guild,
    badge: str | None,
    title: str,
    description: str,
    image_url: str | None,
    requested_reach: int,
    image_urls: list[str] | None = None,
    accent_color: str | None = None,
    button_color: str | None = None,
    cta_label: str | None = None,
    cta_url: str | None = None,
    visit_server_url: str | None = None,
    add_friend_url: str | None = None,
    ad_layout: str | None = None,
    text_scale: float = 1.0,
    bold_words: list[str] | None = None,
    italic_words: list[str] | None = None,
    creative_layout: dict | str | None = None,
    auto_publish: bool = False,
    kind: str = "network",
    price_cents: int = 0,
    payment_status: str = "not_required",
    enforce_source_reach: bool = True,
    plan_override: str | None = None,
    private_order_id: int | None = None,
    invite_override: str | None = None,
) -> int:
    await ensure_user_not_suspended(str(user_id))
    guild_row = await db.execute("SELECT * FROM guilds WHERE id=?", (str(guild.id),), fetch=True)
    if not guild_row or not guild_row["enabled"] or not guild_row["ad_channel_id"]:
        raise ValueError("Configure an ad channel first with `/ad-adchannel #channel`.")
    if not is_eligible_guild(guild):
        raise ValueError(f"Your server needs at least {MIN_MEMBERS} members.")
    # plan_override is reserved for fulfilling a Private Ad that was created and
    # tier-validated before checkout. It is never accepted from the public API.
    plan = (plan_override or await get_user_plan(user_id)).lower().strip()
    if plan not in PLAN_MULTIPLIER:
        raise ValueError("Invalid plan for campaign creation.")
    max_reach = max(1, (guild.member_count or 0) * PLAN_MULTIPLIER[plan])
    if enforce_source_reach and (requested_reach < 1 or requested_reach > max_reach):
        raise ValueError(f"Your {plan.title()} plan allows a maximum requested reach of {max_reach:,} for this server.")
    if requested_reach < 1:
        raise ValueError("Requested reach must be at least 1.")
    image_urls = [u.strip() for u in (image_urls or []) if u and u.strip()]
    if image_url and not image_urls:
        image_urls = [image_url.strip()]
    max_images = {"free": 1, "gold": 2, "diamond": 5, "max": 5}.get(plan, 1)
    if len(image_urls) > max_images:
        raise ValueError(f"Your {plan.title()} plan allows a maximum of {max_images} images per ad.")

    supplied_accent = (accent_color or "").strip()
    standard_accent = "#635BFF"
    supplied_button_color = (button_color or "").strip() or standard_accent
    supplied_cta = (cta_label or "").strip() or "Join Server"
    supplied_cta_url = (cta_url or "").strip()
    supplied_visit_url = (visit_server_url or "").strip()
    supplied_add_friend_url = (add_friend_url or "").strip()
    # Separate layout presets were removed; only the Diamond/MAX element editor can customize positions.
    supplied_layout = "classic"
    normalized_creative_layout = normalize_creative_layout(creative_layout, plan, supplied_layout)
    tier_index = {"free": 0, "gold": 1, "diamond": 2, "max": 3}.get(plan, 0)
    supports_branding = tier_index >= 1
    supports_diamond = tier_index >= 2
    supports_max = plan == "max"

    if badge and not supports_branding:
        raise ValueError("Custom badges require Gold or higher.")
    if not 0.90 <= float(text_scale or 1.0) <= 1.20:
        raise ValueError("Overall text size must be between 90% and 120%. Diamond/MAX per-element text sizes are adjusted in the poster editor.")
    if not supports_branding and abs(float(text_scale or 1.0) - 1.0) > 0.001:
        raise ValueError("Basic text size controls require Gold or higher.")
    normalized_bold_words = []
    for word in (bold_words or []):
        word = str(word).strip()
        if word and word.casefold() not in {w.casefold() for w in normalized_bold_words}:
            normalized_bold_words.append(word[:32])
    normalized_bold_words = normalized_bold_words[:12]
    # Separate italic-word controls were removed; normalize old saved/request values to empty.
    normalized_italic_words = []
    if normalized_bold_words and not supports_branding:
        raise ValueError("Bold keyword formatting requires Gold or higher.")

    accent_is_standard = not supplied_accent or supplied_accent.lower() == standard_accent.lower()
    if supplied_accent and not re.fullmatch(r"#[0-9A-Fa-f]{6}", supplied_accent):
        raise ValueError("Embed/accent color must be a valid hex color such as #635BFF.")
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", supplied_button_color):
        raise ValueError("Button color must be a valid hex color such as #635BFF.")
    if not supports_branding and not accent_is_standard:
        raise ValueError("Custom embed color requires Gold or higher.")
    # The decorative CTA inside the poster is removed; native Discord link buttons remain.
    supplied_button_color = standard_accent
    if supplied_cta != "Join Server":
        raise ValueError("This plan table uses the standard action button label on all plans.")
    if (supplied_cta_url or supplied_visit_url or supplied_add_friend_url) and not supports_max:
        raise ValueError("Custom individual button target URLs are MAX-only.")
    for target_url in (supplied_cta_url, supplied_visit_url, supplied_add_friend_url):
        if target_url and not is_valid_http_url(target_url):
            raise ValueError("Every custom button target must be a valid http(s) URL.")
    if auto_publish and not supports_max:
        raise ValueError("Automatic republishing every 3 hours is exclusive to MAX.")
    # Split/editorial presets were retired. Layout edits are done with the Diamond/MAX element editor.
    supplied_layout = "classic"

    # Defaults are normalized according to the active plan to avoid a stale
    # browser unlocking a higher-tier feature by posting an extra request field.
    accent_color = (supplied_accent or standard_accent) if supports_branding else standard_accent
    button_color = standard_accent
    cta_label = "Join Server"
    cta_url = supplied_cta_url or None
    visit_server_url = supplied_visit_url or None
    add_friend_url = supplied_add_friend_url or None
    ad_layout = "classic"
    if len(title.strip()) == 0 or len(title.strip()) > 80:
        raise ValueError("Headline must contain 1–80 characters.")
    if len(description.strip()) == 0 or len(description.strip()) > 1000:
        raise ValueError("Text must contain 1–1,000 characters.")
    for image in image_urls:
        if not is_valid_http_url(image):
            raise ValueError("Every image must be a valid http(s) URL.")
    ad_channel = guild.get_channel(int(guild_row["ad_channel_id"]))
    readiness = channel_readiness(guild, ad_channel)
    if not readiness["ready"]:
        raise ValueError(format_channel_readiness_error(guild, ad_channel))
    if kind == "private":
        # Private promotions must never silently link to the internal partner
        # server used to distribute the ad. Use the advertiser's invite when
        # provided; otherwise use their Discord profile as the safe destination.
        if invite_override:
            if not is_valid_invite(invite_override):
                raise ValueError("Private Ad server invite must be a valid Discord invite URL.")
            invite = invite_override.strip()
        else:
            invite = f"https://discord.com/users/{int(user_id)}"
    else:
        invite = await ensure_server_invite(guild, ad_channel)
    return await db.execute(
        """INSERT INTO campaigns (guild_id,creator_user_id,private_order_id,kind,plan,badge,title,description,invite_url,image_url,image_urls,accent_color,button_color,cta_label,cta_url,visit_server_url,add_friend_url,ad_layout,text_scale,bold_words,italic_words,creative_layout,auto_publish,last_auto_publish_at,requested_reach,price_cents,payment_status,status,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            str(guild.id), str(user_id), private_order_id, kind, plan, badge.strip() if badge else None, title.strip(), description.strip(),
            invite, image_urls[0] if image_urls else None, json.dumps(image_urls), accent_color, button_color, cta_label, cta_url, visit_server_url, add_friend_url, ad_layout, text_scale, json.dumps(normalized_bold_words), json.dumps(normalized_italic_words), json.dumps(normalized_creative_layout), 1 if auto_publish else 0, db.now_iso() if auto_publish else None, requested_reach, price_cents, payment_status,
            "draft" if payment_status != "pending" else "payment_pending", db.now_iso(),
        ),
    )


async def select_partner_guilds(bot: discord.Client, source_guild: discord.Guild, requested_reach: int, *, randomize: bool = False) -> list[dict]:
    cutoff = (utc_now() - timedelta(minutes=AD_COOLDOWN_MINUTES)).isoformat()
    source_id = str(source_guild.id)
    source_filter = "AND g.id != ?" if not randomize else ""
    query = f"""
        SELECT g.* FROM guilds g
        WHERE g.enabled=1 AND g.banned=0 AND g.ad_channel_id IS NOT NULL
          {source_filter} AND g.member_count >= ?
          AND NOT EXISTS (
            SELECT 1 FROM placements p
            WHERE p.target_guild_id=g.id AND p.posted_at > ? AND p.removed_at IS NULL
          )
        ORDER BY g.member_count DESC, g.updated_at DESC
    """
    params=(MIN_MEMBERS, cutoff) if randomize else (source_id, MIN_MEMBERS, cutoff)
    rows = await db.execute(query, params, fetchall=True)
    candidates=[]
    rejected_visibility=0
    rejected_permissions=0
    rejected_channel=0
    for row in rows:
        target = bot.get_guild(int(row["id"]))
        if not target or not is_eligible_guild(target):
            continue
        channel = target.get_channel(int(row["ad_channel_id"])) if row.get("ad_channel_id") else None
        if not isinstance(channel, discord.TextChannel):
            rejected_channel += 1
            continue
        readiness = channel_readiness(target, channel)
        if not readiness["publicly_visible"]:
            rejected_visibility += 1
            continue
        if not readiness["ready"]:
            rejected_permissions += 1
            continue
        candidates.append({**row, "live_guild": target, "live_channel": channel, "audience": target.member_count or row["member_count"] or 0})
    if randomize:
        random.shuffle(candidates)
    total_available = sum(c["audience"] for c in candidates)
    if total_available < requested_reach:
        detail = []
        if rejected_visibility:
            detail.append(f"{rejected_visibility} partner servers are excluded because their ad channel is not publicly visible")
        if rejected_permissions:
            detail.append(f"{rejected_permissions} Partner-Server wegen fehlender Bot-Rechte")
        suffix = (" Ausgeschlossen: " + "; ".join(detail) + ".") if detail else ""
        raise ValueError(f"Not enough eligible network reach is available right now. Requested {requested_reach:,}, available about {total_available:,}.{suffix}")
    selected=[]
    remaining=requested_reach
    pool=candidates.copy()
    while remaining > 0 and pool and len(selected) < MAX_PLACEMENTS:
        under=[c for c in pool if c["audience"] <= remaining]
        if randomize:
            chosen=random.choice(under or pool)
        elif under:
            chosen=max(under, key=lambda c:c["audience"])
        else:
            chosen=min(pool, key=lambda c:c["audience"])
        selected.append(chosen)
        remaining -= chosen["audience"]
        pool.remove(chosen)
    if remaining > 0:
        raise ValueError("The requested reach would require too many partner placements. Lower the reach slightly.")
    return selected


async def _build_collage(image_urls: list[str]) -> BytesIO | None:
    """Build a legacy collage using the same SSRF-safe, bounded downloader as the poster renderer."""
    if not image_urls:
        return None
    try:
        from PIL import Image
        raw=[]
        for url in image_urls[:5]:
            data = await _download_image(str(url), 8_000_000)
            if data:
                raw.append(data)
        if not raw:
            return None
        imgs=[]
        for data in raw:
            try:
                im=Image.open(BytesIO(data)).convert("RGB")
                im.thumbnail((900, 560), Image.Resampling.LANCZOS)
                tile=Image.new("RGB", (900,560), "#111827")
                x=(900-im.width)//2; y=(560-im.height)//2
                tile.paste(im,(x,y))
                imgs.append(tile)
            except Exception:
                continue
        if not imgs: return None
        if len(imgs)==1:
            out=imgs[0]
        else:
            cols=2
            rows=(len(imgs)+cols-1)//cols
            out=Image.new("RGB", (900*cols,560*rows), "#0b1020")
            for i,im in enumerate(imgs): out.paste(im,((i%cols)*900,(i//cols)*560))
            out.thumbnail((1800,1120), Image.Resampling.LANCZOS)
        buf=BytesIO(); out.save(buf,format="JPEG",quality=88,optimize=True); buf.seek(0)
        return buf
    except Exception:
        return None


async def _download_image(url: str, max_bytes: int = 8_000_000):
    try:
        if not is_valid_http_url(url):
            return None
        import aiohttp

        class PublicOnlyResolver(aiohttp.abc.AbstractResolver):
            def __init__(self):
                self._resolver = aiohttp.resolver.DefaultResolver()

            async def resolve(self, host, port=0, family=0):
                records = await self._resolver.resolve(host, port, family)
                for record in records:
                    try:
                        address = ipaddress.ip_address(record.get("host", ""))
                    except ValueError:
                        raise OSError("Image host resolved to an invalid IP address")
                    if not address.is_global:
                        raise OSError("Image host resolved to a non-public IP address")
                return records

            async def close(self):
                await self._resolver.close()

        connector = aiohttp.TCPConnector(resolver=PublicOnlyResolver(), ttl_dns_cache=0)
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12), connector=connector) as session:
            # Redirects are deliberately disabled so a user-controlled URL cannot
            # redirect the image fetcher into private/cloud metadata networks.
            async with session.get(url, allow_redirects=False) as resp:
                if resp.status != 200:
                    return None
                chunks = []
                total = 0
                async for chunk in resp.content.iter_chunked(64 * 1024):
                    total += len(chunk)
                    if total > max_bytes:
                        return None
                    chunks.append(chunk)
                return b"".join(chunks)
    except Exception:
        return None


def _prepare_clickable_gallery_image(data: bytes) -> tuple[BytesIO, str]:
    """Create a Discord-friendly clickable gallery attachment without oversized source files."""
    from PIL import Image, ImageOps
    source = Image.open(BytesIO(data))
    # Keep small animated GIFs animated; large/oversized images are normalized for reliable multi-attachment posts.
    if getattr(source, "format", "") == "GIF" and getattr(source, "is_animated", False) and len(data) <= 2_000_000:
        buffer = BytesIO(data); buffer.seek(0); return buffer, "gif"
    image = ImageOps.exif_transpose(source).convert("RGBA" if "A" in source.getbands() else "RGB")
    image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    buffer = BytesIO()
    try:
        image.save(buffer, format="WEBP", quality=87, method=6)
        ext = "webp"
    except Exception:
        buffer = BytesIO()
        image.convert("RGB").save(buffer, format="JPEG", quality=85, optimize=True, progressive=True)
        ext = "jpg"
    buffer.seek(0)
    return buffer, ext


async def _render_ad_card(campaign: dict, source_guild: discord.Guild, bot: discord.Client) -> BytesIO:
    """Render a Discord poster from the same normalized, percentage-based layout the website editor stores."""
    from PIL import Image, ImageOps, ImageDraw, ImageFont
    from pathlib import Path
    import io

    width, height = 1920, 1080
    background = (36, 36, 41)
    white = (248, 248, 250)
    body_color = (224, 224, 229)
    muted = (172, 172, 182)
    divider = (73, 73, 82)
    accent = str(campaign.get("accent_color") or "#635BFF").strip()
    try:
        accent_rgb = tuple(int(accent[i:i + 2], 16) for i in (1, 3, 5)) if re.fullmatch(r"#[0-9A-Fa-f]{6}", accent) else (99, 91, 255)
    except Exception:
        accent_rgb = (99, 91, 255)

    canvas = Image.new("RGB", (width, height), background)
    draw = ImageDraw.Draw(canvas)
    font_files = []
    for root in ("/usr/share/fonts", "/usr/local/share/fonts", "/app/fonts", "/var/data/fonts"):
        try:
            font_files.extend(Path(root).rglob("*"))
        except Exception:
            pass

    def font_path(bold: bool = False, italic: bool = False):
        candidates = [p for p in font_files if p.is_file() and p.suffix.lower() in {".ttf", ".otf"}]
        if candidates:
            def score(path):
                name = path.name.lower().replace(" ", "")
                is_bold = any(k in name for k in ("bold", "semibold", "demi", "medium"))
                is_italic = any(k in name for k in ("italic", "oblique"))
                family = "ggsans" in name or "inter" in name or "dejavusans" in name or "notosans" in name
                return (0 if family else 1, 0 if is_bold == bold else 1, 0 if is_italic == italic else 1, len(name))
            candidates.sort(key=score)
            return str(candidates[0])
        for family in ("/usr/share/fonts/opentype/inter/InterDisplay", "/usr/share/fonts/opentype/inter/Inter", "/usr/share/fonts/truetype/noto/NotoSans", "/usr/share/fonts/truetype/dejavu/DejaVuSans"):
            suffix = "-BoldItalic" if bold and italic else "-Bold" if bold else "-Italic" if italic else "-Regular"
            ext = ".otf" if "opentype" in family else ".ttf"
            candidate = family + suffix + ext
            if Path(candidate).is_file():
                return candidate
        return None

    font_cache = {}
    def font(size: int, bold: bool = False, italic: bool = False):
        key = (max(10, int(size)), bool(bold), bool(italic))
        if key not in font_cache:
            try:
                path = font_path(bold, italic)
                font_cache[key] = ImageFont.truetype(path, key[0]) if path else ImageFont.load_default()
            except Exception:
                font_cache[key] = ImageFont.load_default()
        return font_cache[key]

    preset = str(campaign.get("ad_layout") or "classic").lower()
    raw_layout = campaign.get("creative_layout") or "{}"
    try:
        layout = normalize_creative_layout(raw_layout, str(campaign.get("plan") or "free"), preset, reject_locked=False)
    except Exception:
        layout = default_creative_layout(preset)

    def rect(key: str):
        item = layout.get(key) or CREATIVE_LAYOUT_DEFAULTS[key]
        x0 = int(max(0, min(100, float(item.get("x", 0)))) * width / 100)
        y0 = int(max(0, min(100, float(item.get("y", 0)))) * height / 100)
        x1 = int(max(0, min(100, float(item.get("x", 0)) + float(item.get("w", 1)))) * width / 100)
        y1 = int(max(0, min(100, float(item.get("y", 0)) + float(item.get("h", 1)))) * height / 100)
        return x0, y0, max(x0 + 10, x1), max(y0 + 10, y1)

    # Keep the legacy key for old saved JSON, but do not render the in-art CTA.
    if "cta_art" in layout:
        layout["cta_art"]["visible"] = False

    def visible(key: str) -> bool:
        return bool((layout.get(key) or {}).get("visible", True))

    def element_scale(key: str) -> float:
        try: value=float((layout.get(key) or {}).get("font_scale",1.0))
        except (TypeError,ValueError): value=1.0
        return max(0.5,min(2.0,value))

    advertiser = source_guild.name
    avatar_bytes = None
    creator_id = campaign.get("creator_user_id")
    if creator_id:
        try:
            user = bot.get_user(int(creator_id)) or await bot.fetch_user(int(creator_id))
            advertiser = getattr(user, "display_name", None) or getattr(user, "global_name", None) or getattr(user, "name", None) or advertiser
            avatar_url = getattr(getattr(user, "display_avatar", None), "url", None)
            if avatar_url:
                avatar_bytes = await _download_image(str(avatar_url), 2_000_000)
        except Exception:
            pass

    tier = str(campaign.get("plan") or "free").strip().lower()
    tier_label = {"gold": "GOLD", "diamond": "DIAMOND", "max": "MAX"}.get(tier, "")
    custom_badge = str(campaign.get("badge") or "").strip()[:24]

    raw_urls = []
    try:
        value = campaign.get("image_urls") or "[]"
        raw_urls = json.loads(value) if isinstance(value, str) else list(value)
    except Exception:
        raw_urls = []
    if not raw_urls and campaign.get("image_url"):
        raw_urls = [campaign["image_url"]]
    loaded = []
    if visible("images"):
        for url in raw_urls[:5]:
            data = await _download_image(url)
            if not data:
                continue
            try:
                loaded.append(Image.open(io.BytesIO(data)).convert("RGB"))
            except Exception:
                pass

    # Never draw an empty image panel or a fake placeholder card. If none of the
    # user's real images can be loaded, use a text-first composition. When the
    # title/description still use the preset defaults, expand them to the whole
    # poster width; explicitly customized Diamond/MAX positions are preserved.
    if not loaded:
        layout["images"]["visible"] = False
        layout["cta_art"]["visible"] = False
        preset_defaults = default_creative_layout(preset)
        # The default accent strip belonged to the old image column. Hide it
        # in text-first ads, but keep it if a Diamond/MAX user moved it on purpose.
        line_item = layout.get("accent_line") or {}
        line_default = preset_defaults.get("accent_line") or {}
        line_at_default = all(abs(float(line_item.get(axis, line_default.get(axis, 0))) - float(line_default.get(axis, 0))) < 0.02 for axis in ("x", "y", "w", "h"))
        if line_at_default:
            line_item["visible"] = False
            layout["accent_line"] = line_item
        title_text_for_flow = str(campaign.get("title") or "Your community").strip()
        try:
            visual_scale = float(campaign.get("text_scale") or 1.0) * float((layout.get("title") or {}).get("font_scale", 1.0))
        except (TypeError, ValueError):
            visual_scale = 1.0
        chars_per_line = max(22, int(48 / max(0.6, visual_scale)))
        title_lines = max(1, min(4, int(math.ceil(max(1, len(title_text_for_flow)) / chars_per_line))))
        title_height = float(max(8, min(30, title_lines * 8)))
        description_y = min(62.0, 17.0 + title_height + 2.0)
        # With no artwork, flow copy from the title instead of leaving an empty
        # image column or a large gap. Preserve intentionally customized Diamond/MAX
        # geometries; only replace unchanged preset defaults.
        text_rects = (
            ("title", {"x": 3.3, "y": 17.0, "w": 93.4, "h": title_height}),
            ("description", {"x": 3.3, "y": description_y, "w": 93.4, "h": max(18.0, 88.0-description_y)}),
        )
        for key, text_rect in text_rects:
            item = layout.get(key) or {}
            base = preset_defaults.get(key) or {}
            at_default = all(abs(float(item.get(axis, base.get(axis, 0))) - float(base.get(axis, 0))) < 0.02 for axis in ("x", "y", "w", "h"))
            if at_default:
                item.update(text_rect)
                layout[key] = item

    # All elements below use percentages from the drag editor; positions and visibility
    # therefore match the preview and can be saved with the campaign.
    if visible("accent_line"):
        x0, y0, x1, y1 = rect("accent_line")
        draw.rounded_rectangle((x0, y0, x1, y1), radius=max(3, (y1-y0)//2), fill=accent_rgb)

    if visible("avatar"):
        x0, y0, x1, y1 = rect("avatar")
        size = max(12, min(x1-x0, y1-y0))
        x1, y1 = x0 + size, y0 + size
        if avatar_bytes:
            try:
                avatar_image = ImageOps.fit(Image.open(io.BytesIO(avatar_bytes)).convert("RGB"), (size, size), method=Image.Resampling.LANCZOS)
                mask = Image.new("L", (size, size), 0)
                ImageDraw.Draw(mask).ellipse((0, 0, size-1, size-1), fill=255)
                canvas.paste(avatar_image, (x0, y0), mask)
            except Exception:
                avatar_bytes = None
        if not avatar_bytes:
            initials = "".join(part[:1] for part in advertiser.split()[:2]).upper() or "A"
            draw.ellipse((x0, y0, x1, y1), fill=(61, 61, 69))
            face = font(int(size*.42), True)
            bbox = draw.textbbox((0, 0), initials, font=face)
            draw.text((x0+(size-(bbox[2]-bbox[0]))/2, y0+(size-(bbox[3]-bbox[1]))/2-2), initials, font=face, fill=white)

    if visible("advertiser"):
        x0, y0, x1, y1 = rect("advertiser")
        face = font(max(10, min(64, int((y1-y0)*.58*element_scale("advertiser")))), True)
        name = str(advertiser)[:48]
        while name and draw.textlength(name, font=face) > (x1-x0):
            name = name[:-1]
        if name:
            draw.text((x0, y0 + max(0, (y1-y0-face.size)//2)), name, font=face, fill=white)

    def draw_badge(key: str, text: str, fill, outline, color):
        if not visible(key) or not text:
            return
        x0, y0, x1, y1 = rect(key)
        if x1-x0 < 16 or y1-y0 < 12:
            return
        draw.rounded_rectangle((x0, y0, x1, y1), radius=max(8, min(20, (y1-y0)//3)), fill=fill, outline=outline, width=2)
        size = max(8, min(48, int((y1-y0)*.40*element_scale(key))))
        face = font(size, True)
        label = text.upper()
        while label and draw.textlength(label, font=face) > (x1-x0-18) and size > 10:
            size -= 1
            face = font(size, True)
        bbox = draw.textbbox((0, 0), label, font=face)
        tx = x0 + max(6, ((x1-x0) - (bbox[2]-bbox[0]))/2)
        ty = y0 + max(1, ((y1-y0) - (bbox[3]-bbox[1]))/2 - 1)
        draw.text((tx, ty), label, font=face, fill=color)

    if tier_label:
        if tier == "gold":
            draw_badge("tier_badge", tier_label, (72, 58, 24), (218, 178, 66), (255, 225, 145))
        else:
            draw_badge("tier_badge", tier_label, (31, 58, 76), (94, 190, 235), (190, 235, 255))
    draw_badge("custom_badge", custom_badge, (53, 53, 61), divider, white)

    if visible("images") and loaded:
        x0, y0, x1, y1 = rect("images")
        bw, bh = max(10, x1-x0), max(10, y1-y0)
        draw.rounded_rectangle((x0, y0, x1, y1), radius=24, fill=(48, 48, 55), outline=accent_rgb, width=3)
        gap = 10
        cols = 1 if len(loaded) == 1 else 2
        rows = (len(loaded) + cols - 1) // cols
        cell_w = max(1, (bw - gap*(cols-1)) // cols)
        cell_h = max(1, (bh - gap*(rows-1)) // rows)
        image_canvas = Image.new("RGB", (bw, bh), (48, 48, 55))
        for index, image in enumerate(loaded):
            col, row = index % cols, index // cols
            cx, cy = col*(cell_w+gap), row*(cell_h+gap)
            image_canvas.paste(ImageOps.fit(image, (cell_w, cell_h), method=Image.Resampling.LANCZOS), (cx, cy))
        mask = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw-1, bh-1), radius=22, fill=255)
        canvas.paste(image_canvas, (x0, y0), mask)
        draw.rounded_rectangle((x0, y0, x1, y1), radius=24, outline=accent_rgb, width=3)

    try:
        scale = float(campaign.get("text_scale") or 1.0)
    except (TypeError, ValueError):
        scale = 1.0
    scale = max(.8, min(1.6, scale))
    title = str(campaign.get("title") or "Your community").strip()
    body = str(campaign.get("description") or "").strip()
    try:
        raw = campaign.get("bold_words") or "[]"
        bold_set = {str(w).strip().casefold() for w in (json.loads(raw) if isinstance(raw, str) else list(raw)) if str(w).strip()}
    except Exception:
        bold_set = set()
    try:
        raw = campaign.get("italic_words") or "[]"
        italic_set = {str(w).strip().casefold() for w in (json.loads(raw) if isinstance(raw, str) else list(raw)) if str(w).strip()}
    except Exception:
        italic_set = set()

    def draw_text_box(key: str, text: str, base_size: int, fill, *, bold_default=False, rich=False, max_lines=20):
        if not visible(key) or not text:
            return
        x0, y0, x1, y1 = rect(key)
        bw, bh = x1-x0, y1-y0
        if bw < 20 or bh < 14:
            return
        size = max(8, int(base_size * scale * element_scale(key)))
        line_spacing = max(2, int(size*.18))
        def face_for(token):
            word = re.sub(r"[^\wÀ-ÿ-]", "", token, flags=re.UNICODE).casefold()
            is_bold = bold_default or (rich and word in bold_set)
            is_italic = rich and word in italic_set
            return font(size, is_bold, is_italic)
        # Wrap according to the widest glyph run and keep all painting clipped to the element box.
        tokens = text.split()
        lines=[]; current=[]; current_w=0
        for token in tokens:
            f=face_for(token); word_w=draw.textlength(token, font=f); space_w=draw.textlength(" ", font=f)
            proposed=word_w + (space_w if current else 0)
            if current and current_w + proposed > bw-8:
                lines.append(current); current=[token]; current_w=word_w
            else:
                current.append(token); current_w += proposed
        if current: lines.append(current)
        if len(lines)>max_lines:
            lines=lines[:max_lines]
            last=lines[-1]
            if last:
                last[-1]=last[-1].rstrip(".,;:") + "…"
        layer=Image.new("RGBA", (bw, bh), (0,0,0,0)); ld=ImageDraw.Draw(layer)
        yy=0
        for line in lines:
            xx=0
            for i, token in enumerate(line):
                f=face_for(token)
                ld.text((xx, yy), token, font=f, fill=fill)
                xx += ld.textlength(token, font=f)
                if i < len(line)-1:
                    space_font=face_for(" ")
                    xx += ld.textlength(" ", font=space_font)
            line_h=max(font(size, True).size, size)
            yy += line_h + line_spacing
            if yy >= bh: break
        canvas.paste(layer, (x0, y0), layer)

    draw_text_box("title", title, 68, white, bold_default=True, max_lines=4)
    draw_text_box("description", body, 39, body_color, rich=True, max_lines=18)

    # The decorative in-art CTA has been removed; actual Discord link buttons remain below the poster.

    if visible("reach"):
        draw_text_box("reach", f"Reach: {int(campaign.get('requested_reach') or 0):,}", 32, white, bold_default=True, max_lines=1)
    if tier == "free" and visible("watermark"):
        draw_text_box("watermark", "This ad was created free with AdVance.", 25, (215,215,221), max_lines=1)

    out = BytesIO()
    canvas.save(out, format="PNG", optimize=True)
    out.seek(0)
    return out

def friendly_discord_post_error(exc: discord.HTTPException) -> str:
    """Return actionable copy without leaking raw Cloudflare HTML into chat/UI."""
    status = int(getattr(exc, "status", 0) or 0)
    raw = str(getattr(exc, "text", "") or "")
    combined = (raw + "\n" + str(exc)).lower()

    cloudflare_1015 = status == 429 and (
        "1015" in combined or "cloudflare" in combined or "<!doctype html" in combined or "access denied" in combined
    )
    if cloudflare_1015:
        return (
            "Discord's edge protection is temporarily blocking the server running AdVance "
            "(Cloudflare Error 1015 / HTTP 429). This is a temporary host/IP rate block, "
            "not an ad-content problem. This ad was not published; AdVance will remove any "
            "partial ad placements where Discord still permits deletion. Stop retrying for now, "
            "wait at least 10–30 minutes, then try once. If it keeps happening, the hosting provider "
            "may need to investigate or use a different outbound IP.\n"
            "Learn more — Cloudflare Error 1015: <https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-1xxx-errors/error-1015/>\n"
            "Discord API rate limits: <https://discord.com/developers/docs/topics/rate-limits>\n"
            "Discord rate-limit support: <https://dis.gd/rate-limit>\n"
            "Contact Discord Support: <https://support.discord.com/hc/en-us/requests/new>"
        )

    if status == 429:
        retry_seconds = None
        try:
            payload = json.loads(raw)
            retry_seconds = max(1, int(math.ceil(float(payload.get("retry_after", 0)))))
        except (ValueError, TypeError, json.JSONDecodeError, AttributeError):
            pass
        wait_copy = f" Wait about {retry_seconds} second(s) before retrying." if retry_seconds else " Wait a little before retrying."
        return (
            "Discord rate-limited this publish request (HTTP 429). No ad was confirmed as published."
            + wait_copy
            + " Learn more: <https://discord.com/developers/docs/topics/rate-limits> or <https://dis.gd/rate-limit>"
        )

    if status == 403:
        return (
            "Discord refused the ad message (HTTP 403). Check that AdVance still has View Channel, "
            "Send Messages, Attach Files, Embed Links and Create Invite permissions in the ad channel, "
            "and that @everyone can view it. If permissions are correct, contact Discord Support: "
            "<https://support.discord.com/hc/en-us/requests/new>"
        )
    if status == 404:
        return "Discord could not find the target channel or server (HTTP 404). Refresh the configured ad channel and try again."
    code = getattr(exc, "code", None)
    code_copy = f" (Discord code {code})" if code not in (None, 0, "0") else ""
    return (
        f"Discord rejected the ad message (HTTP {status or 'unknown'}{code_copy}). "
        "AdVance stopped this publish attempt. Check the bot's channel access and try again later. "
        "If this continues, contact Discord Support: <https://support.discord.com/hc/en-us/requests/new>"
    )


class AdReportModal(discord.ui.Modal, title="Report this AdVance ad"):
    """Collect a short report with server-side duplicate and rate-limit checks."""
    reason = discord.ui.TextInput(
        label="What is wrong with this ad?",
        style=discord.TextStyle.paragraph,
        min_length=10,
        max_length=500,
        required=True,
        placeholder="Explain the scam, spam, impersonation or other concern…",
    )

    def __init__(self, placement_id: int, message_id: str):
        super().__init__(timeout=300)
        self.placement_id = int(placement_id)
        self.message_id = str(message_id)

    async def on_submit(self, interaction: discord.Interaction):
        placement = await db.execute(
            """SELECT p.id, p.message_id, c.title, c.creator_user_id, c.status AS campaign_status
               FROM placements p JOIN campaigns c ON c.id=p.campaign_id
               WHERE p.id=? AND p.message_id=?""",
            (self.placement_id, self.message_id), fetch=True,
        )
        if not placement:
            return await interaction.response.send_message("This ad is no longer available to report.", ephemeral=True)
        reporter_id = str(interaction.user.id)
        if reporter_id == str(placement.get("creator_user_id") or ""):
            return await interaction.response.send_message("You cannot report your own ad.", ephemeral=True)
        existing = await db.execute(
            "SELECT id FROM reports WHERE placement_id=? AND reporter_id=?",
            (self.placement_id, reporter_id), fetch=True,
        )
        if existing:
            return await interaction.response.send_message("You have already reported this ad. The existing report is in the admin queue.", ephemeral=True)
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        recent = await db.execute(
            "SELECT COUNT(*) AS n FROM reports WHERE reporter_id=? AND created_at>?",
            (reporter_id, cutoff), fetch=True,
        )
        if int((recent or {}).get("n", 0) or 0) >= 5:
            return await interaction.response.send_message("For safety, you can submit at most five ad reports per hour. Please try again later.", ephemeral=True)
        reason = str(self.reason.value or "").strip()
        if len(reason) < 10:
            return await interaction.response.send_message("Please add a little more detail (at least 10 characters).", ephemeral=True)
        await db.execute(
            "INSERT INTO reports(placement_id,reporter_id,reason,created_at,status) VALUES (?,?,?,?, 'open') ON CONFLICT(placement_id,reporter_id) DO NOTHING",
            (self.placement_id, reporter_id, reason[:500], db.now_iso()),
        )
        await interaction.response.send_message("Thanks. Your report was sent securely to the AdVance moderation queue.", ephemeral=True)


class AdReportButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Report ad", style=discord.ButtonStyle.secondary, emoji="🚩", custom_id="advance:report_ad")

    async def callback(self, interaction: discord.Interaction):
        message_id = str(getattr(interaction.message, "id", "") or "")
        if not message_id:
            return await interaction.response.send_message("This ad could not be identified. Please try again from the ad message.", ephemeral=True)
        placement = await db.execute(
            """SELECT p.id, c.creator_user_id FROM placements p
               JOIN campaigns c ON c.id=p.campaign_id WHERE p.message_id=?""",
            (message_id,), fetch=True,
        )
        if not placement:
            return await interaction.response.send_message("This ad is no longer available to report.", ephemeral=True)
        if str(placement.get("creator_user_id") or "") == str(interaction.user.id):
            return await interaction.response.send_message("You cannot report your own ad.", ephemeral=True)
        await interaction.response.send_modal(AdReportModal(int(placement["id"]), message_id))


class AdReportView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(AdReportButton())


async def render_and_post_campaign(bot: discord.Client, campaign: dict, source_guild: discord.Guild, targets: list[dict]) -> list[tuple[discord.Guild, discord.TextChannel, discord.Message, int]]:
    posted=[]
    try:
        from .config import API_BASE_URL, BOT_NAME
        for target_info in targets:
            target=target_info["live_guild"]; channel=target_info["live_channel"]
            card=await _render_ad_card(campaign, source_guild, bot)
            # The decorative in-art CTA is intentionally removed; actual link buttons
            # remain below the poster so the creative image contains no fake button.
            creator_id=campaign.get("creator_user_id")
            cta=(campaign.get("cta_label") or "Join Server")[:24]
            view=discord.ui.View(timeout=None)
            view.add_item(AdReportButton())
            invite_url=(campaign.get("invite_url") or "").strip()
            valid_invite = bool(invite_url and is_valid_invite(invite_url))
            custom_visit = (campaign.get("visit_server_url") or "").strip()
            if custom_visit or valid_invite:
                visit_target = custom_visit or invite_url
                if is_valid_http_url(visit_target):
                    view.add_item(discord.ui.Button(label="Visit Server", style=discord.ButtonStyle.link, url=visit_target))
            cta_target = (campaign.get("cta_url") or f"{API_BASE_URL}/go/{campaign['id']}")
            if campaign.get("kind") == "private" and not valid_invite and not campaign.get("cta_url"):
                cta = "View Profile"
            view.add_item(discord.ui.Button(label=cta, style=discord.ButtonStyle.link, url=cta_target))
            if creator_id:
                view.add_item(discord.ui.Button(label="Add Friend", style=discord.ButtonStyle.link, url=(campaign.get("add_friend_url") or f"https://discord.com/users/{int(creator_id)}")))
            files_to_send=[discord.File(card, filename="advance-ad.png")]
            # Attach original uploaded images as separate Discord attachments too. Discord
            # renders them as a native clickable image gallery beneath the designed poster.
            try:
                raw_gallery=campaign.get("image_urls") or "[]"
                gallery_urls=json.loads(raw_gallery) if isinstance(raw_gallery,str) else list(raw_gallery)
            except Exception:
                gallery_urls=[]
            if not creative_element_visible(campaign, "images", True):
                gallery_urls = []
            for image_index, image_url in enumerate(gallery_urls[:5], start=1):
                image_bytes=await _download_image(str(image_url), 8_000_000)
                if not image_bytes:
                    continue
                try:
                    from PIL import Image as _GalleryImage
                    _GalleryImage.open(BytesIO(image_bytes)).verify()
                    gallery_file, extension = _prepare_clickable_gallery_image(image_bytes)
                except Exception:
                    continue
                files_to_send.append(discord.File(gallery_file, filename=f"ad-gallery-{image_index}.{extension}"))
            # An image attachment posted alongside a multi-image gallery is often
            # rendered by Discord as a small attachment tile. Pin the poster as the
            # message's image-only embed (no title, description or color bar) while
            # preserving clickable gallery attachments underneath.
            poster_embed = discord.Embed()
            poster_embed.set_image(url="attachment://advance-ad.png")
            message=await channel.send(embed=poster_embed, view=view, files=files_to_send, allowed_mentions=discord.AllowedMentions.none())
            posted.append((target,channel,message,target_info["audience"]))
            # Do not send promotional follow-up messages to partner channels.
            # Website links are shown privately to the person creating a new ad.
    except discord.HTTPException as exc:
        for target,channel,message,_ in posted:
            try: await message.delete()
            except Exception: pass
        safe_message = friendly_discord_post_error(exc)
        print(f"[AdVance] Ad publish failed with Discord HTTP {getattr(exc, 'status', 'unknown')}; detail sanitized for users.")
        raise ValueError(safe_message) from exc
    return posted


async def get_manual_publish_status(user_id: str, plan: str | None = None) -> dict:
    """Return one account-wide manual launch/push status shared by website and bot."""
    plan = (plan or await get_user_plan(str(user_id))).lower().strip()
    cooldown = MANUAL_PUSH_COOLDOWN_MINUTES.get(plan, MANUAL_PUSH_COOLDOWN_MINUTES["free"])
    limit = DAILY_PUSH_LIMITS.get(plan, DAILY_PUSH_LIMITS["free"])
    cutoff = (utc_now() - timedelta(hours=24)).isoformat()
    latest = await db.execute(
        "SELECT created_at FROM push_events WHERE creator_user_id=? AND push_type IN ('launch','manual') ORDER BY created_at DESC LIMIT 1",
        (str(user_id),), fetch=True,
    )
    count_row = await db.execute(
        "SELECT COUNT(*) AS n FROM push_events WHERE creator_user_id=? AND created_at>? AND push_type IN ('launch','manual')",
        (str(user_id), cutoff), fetch=True,
    )
    used = int((count_row or {}).get("n", 0) or 0)
    last_stamp = (latest or {}).get("created_at")
    remaining = 0
    if last_stamp:
        try:
            previous_dt = datetime.fromisoformat(str(last_stamp))
            if previous_dt.tzinfo is None:
                previous_dt = previous_dt.replace(tzinfo=timezone.utc)
            remaining = max(0, int(math.ceil((previous_dt + timedelta(minutes=cooldown) - utc_now()).total_seconds())))
        except (TypeError, ValueError):
            remaining = 0
    daily_blocked = used >= limit
    allowed = remaining <= 0 and not daily_blocked
    if daily_blocked:
        message = f"Your {plan.title()} plan has used {used}/{limit} manual launches/pushes in the last 24 hours."
    elif remaining > 0:
        message = f"Your {plan.title()} plan allows one manual launch/push every {cooldown} minutes. Try again in about {max(1, math.ceil(remaining / 60))} minute(s)."
    else:
        message = "You can publish a new ad."
    return {"plan": plan, "plan_name": plan.title() if plan != "max" else "MAX", "allowed": allowed,
            "cooldown_minutes": cooldown, "remaining_seconds": remaining, "daily_used": used,
            "daily_limit": limit, "last_manual_push_at": last_stamp, "message": message}


async def _check_daily_push_limit(source_guild: discord.Guild, plan: str, user_id: str | None = None) -> None:
    """Limit actual push actions over a rolling 24-hour window.

    `placements` contains one row per destination, not one row per push. The
    push_events table records one event after each successful campaign launch
    or republish, so a push to 10 partners still consumes one allowance.
    """
    cutoff = (utc_now() - timedelta(hours=24)).isoformat()
    if user_id:
        row = await db.execute(
            "SELECT COUNT(*) AS n FROM push_events WHERE creator_user_id=? AND created_at>? AND push_type IN ('launch','manual')",
            (str(user_id), cutoff), fetch=True,
        )
    else:
        row = await db.execute(
            "SELECT COUNT(*) AS n FROM push_events WHERE source_guild_id=? AND created_at>? AND push_type IN ('launch','manual')",
            (str(source_guild.id), cutoff), fetch=True,
        )
    limit = DAILY_PUSH_LIMITS.get(plan, DAILY_PUSH_LIMITS["free"])
    used = int((row or {}).get("n", 0) or 0)
    if used >= limit:
        raise ValueError(f"Daily push limit reached for {plan.title()}: {used}/{limit} pushes in the last 24 hours. Your limit resets as older pushes pass 24 hours.")


async def _record_push_event(campaign: dict, source_guild: discord.Guild, push_type: str, created_at: str) -> None:
    creator = str(campaign.get("creator_user_id") or "unknown")
    await db.execute(
        "INSERT INTO push_events (campaign_id,source_guild_id,creator_user_id,push_type,created_at) VALUES (?,?,?,?,?)",
        (int(campaign["id"]), str(source_guild.id), creator, push_type, created_at),
    )


_DAILY_PUSH_LOCKS: dict[str, asyncio.Lock] = {}


async def start_campaign(bot: discord.Client, campaign_id: int, source_guild: discord.Guild) -> dict:
    # Serialize launch/push checks by advertiser, not only by campaign, so fast
    # clicks across two ads cannot race past the rolling daily limit.
    identity = await db.execute("SELECT creator_user_id FROM campaigns WHERE id=? AND guild_id=?", (campaign_id, str(source_guild.id)), fetch=True)
    if not identity:
        raise ValueError("Campaign not found on this server.")
    lock_key = str(identity.get("creator_user_id") or f"guild:{source_guild.id}")
    lock = _DAILY_PUSH_LOCKS.setdefault(lock_key, asyncio.Lock())
    async with lock:
        return await _start_campaign_locked(bot, campaign_id, source_guild)


async def _start_campaign_locked(bot: discord.Client, campaign_id: int, source_guild: discord.Guild) -> dict:
    campaign=await db.execute("SELECT * FROM campaigns WHERE id=? AND guild_id=?", (campaign_id,str(source_guild.id)), fetch=True)
    if not campaign:
        raise ValueError("Campaign not found on this server.")
    await ensure_user_not_suspended(str(campaign.get("creator_user_id") or ""))
    if campaign["status"] == "active":
        raise ValueError("That campaign is already active.")
    if campaign["payment_status"] == "pending":
        raise ValueError("Payment is still pending for this campaign.")
    current_plan = await get_user_plan(str(campaign.get("creator_user_id") or ""))
    creator_id = str(campaign.get("creator_user_id") or "")
    if campaign["kind"] != "private" and creator_id:
        status = await get_manual_publish_status(creator_id, current_plan)
        # Older campaigns may predate push_events; retain their per-campaign timestamp as a safe fallback.
        if not status.get("last_manual_push_at"):
            previous = campaign.get("last_manual_push_at") or campaign.get("started_at")
            if previous:
                try:
                    last_dt = datetime.fromisoformat(str(previous))
                    if last_dt.tzinfo is None: last_dt = last_dt.replace(tzinfo=timezone.utc)
                    status["remaining_seconds"] = max(0, math.ceil((last_dt + timedelta(minutes=status["cooldown_minutes"]) - utc_now()).total_seconds()))
                    if status["remaining_seconds"] > 0:
                        status["allowed"] = False
                        status["message"] = f"Your {current_plan.title()} plan allows one manual launch/push every {status['cooldown_minutes']} minutes. Try again in about {max(1, math.ceil(status['remaining_seconds']/60))} minute(s)."
                except (TypeError, ValueError): pass
        if status["remaining_seconds"] > 0:
            raise ValueError(status["message"])
        if status["daily_used"] >= status["daily_limit"]:
            raise ValueError(status["message"])
        await _check_daily_push_limit(source_guild, current_plan, creator_id)
    selected=await select_partner_guilds(bot, source_guild, int(campaign["requested_reach"] or 0), randomize=(campaign["kind"] == "private"))
    posted=await render_and_post_campaign(bot,campaign,source_guild,selected)
    await finalize_campaign_media(campaign, posted)
    total=0
    ids=[]
    for target,channel,message,audience in posted:
        total += audience
        ids.append(await db.execute(
            """INSERT INTO placements (campaign_id,source_guild_id,target_guild_id,message_id,target_channel_id,target_channel_name,target_audience,combined_audience,posted_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (campaign_id,str(source_guild.id),str(target.id),str(message.id),str(channel.id),channel.name,audience,(source_guild.member_count or 0)+audience,db.now_iso()),
        ))
    if not ids:
        raise ValueError("The ad could not be recorded after posting.")
    launch_stamp = db.now_iso()
    if campaign.get("kind") != "private":
        await _record_push_event(campaign, source_guild, "launch", launch_stamp)
    await db.execute(
        "UPDATE campaigns SET status='active',started_at=?,stopped_at=NULL,last_manual_push_at=?,last_auto_publish_at=CASE WHEN auto_publish=1 THEN ? ELSE last_auto_publish_at END WHERE id=?",
        (launch_stamp, launch_stamp, launch_stamp, campaign_id),
    )
    return {"placement_ids":ids,"partner_count":len(ids),"target_audience":total,"requested_reach":int(campaign["requested_reach"]),"campaign_id":campaign_id}


_REPUBLISH_LOCKS: dict[int, asyncio.Lock] = {}


async def republish_campaign(bot: discord.Client, campaign_id: int, source_guild: discord.Guild, *, automatic: bool = False) -> dict:
    identity = await db.execute("SELECT creator_user_id FROM campaigns WHERE id=? AND guild_id=?", (campaign_id, str(source_guild.id)), fetch=True)
    if not identity:
        raise ValueError("Choose an active campaign to push again.")
    await ensure_user_not_suspended(str(identity.get("creator_user_id") or ""))
    lock_key = str(identity.get("creator_user_id") or f"guild:{source_guild.id}")
    # The user lock protects daily quotas across different campaigns; the inner
    # campaign lock still prevents duplicate presses on the same campaign.
    user_lock = _DAILY_PUSH_LOCKS.setdefault(lock_key, asyncio.Lock())
    async with user_lock:
        return await _republish_campaign_with_lock(bot, campaign_id, source_guild, automatic=automatic)


async def refresh_discord_hosted_media_urls(bot: discord.Client, campaign: dict) -> dict:
    """Refresh ordinary-ad gallery URLs from a live Discord placement.

    Discord may return expiring signed CDN query parameters. Read the existing
    source placement again before each push so manual republishing uses fresh
    attachment URLs rather than relying on the originally saved signature.
    """
    if str(campaign.get("plan") or "").lower() == "max" and bool(campaign.get("auto_publish")):
        return campaign
    campaign_id = int(campaign["id"])
    placements = await db.execute(
        "SELECT * FROM placements WHERE campaign_id=? AND removed_at IS NULL ORDER BY posted_at ASC",
        (campaign_id,), fetchall=True,
    )
    for placement in placements or []:
        try:
            guild = bot.get_guild(int(placement["target_guild_id"]))
            channel = guild.get_channel(int(placement["target_channel_id"])) if guild else None
            if not isinstance(channel, discord.TextChannel):
                continue
            message = await channel.fetch_message(int(placement["message_id"]))
            urls = []
            for attachment in getattr(message, "attachments", []) or []:
                filename = str(getattr(attachment, "filename", "") or "")
                url = str(getattr(attachment, "url", "") or "")
                if filename.startswith("ad-gallery-") and url.startswith("https://") and url not in urls:
                    urls.append(url)
            if urls:
                old_urls = campaign.get("image_urls") or "[]"
                campaign["image_url"] = urls[0]
                campaign["image_urls"] = json.dumps(urls)
                await db.execute("UPDATE campaigns SET image_url=?,image_urls=? WHERE id=?", (urls[0], json.dumps(urls), campaign_id))
                # Older campaigns may still point at AdVance-owned BYTEA uploads.
                # Once we have a live Discord attachment URL, delete those legacy
                # source copies so repeated pushes do not keep consuming DB space.
                await delete_uploaded_assets(old_urls)
                break
        except (discord.HTTPException, discord.NotFound, ValueError):
            continue
    return campaign


async def _republish_campaign_with_lock(bot: discord.Client, campaign_id: int, source_guild: discord.Guild, *, automatic: bool = False) -> dict:
    # Central enforcement protects both slash-command and website callers. A
    # per-campaign lock prevents two fast clicks from bypassing the cooldown.
    lock = _REPUBLISH_LOCKS.setdefault(int(campaign_id), asyncio.Lock())
    async with lock:
        campaign = await db.execute("SELECT * FROM campaigns WHERE id=? AND guild_id=?", (campaign_id, str(source_guild.id)), fetch=True)
        if not campaign or campaign.get("status") != "active":
            raise ValueError("Choose an active campaign to push again.")
        if campaign.get("payment_status") == "pending":
            raise ValueError("Payment is still pending for this campaign.")
        if automatic and (campaign.get("plan") != "max" or not campaign.get("auto_publish")):
            raise ValueError("Automatic publishing is available only for MAX campaigns with /autopublish enabled.")
        if not automatic:
            campaign = await refresh_discord_hosted_media_urls(bot, campaign)

        field = "last_auto_publish_at" if automatic else "last_manual_push_at"
        old_stamp = campaign.get(field)
        now = utc_now()
        if not automatic:
            plan = await get_user_plan(str(campaign.get("creator_user_id") or ""))
            if campaign.get("kind") != "private":
                await _check_daily_push_limit(source_guild, plan, str(campaign.get("creator_user_id") or "") or None)
            cooldown_minutes = MANUAL_PUSH_COOLDOWN_MINUTES.get(plan, 180)
            if campaign.get("kind") != "private":
                status = await get_manual_publish_status(str(campaign.get("creator_user_id") or ""), plan)
                cooldown_minutes = status["cooldown_minutes"]
                if status["remaining_seconds"] > 0:
                    raise ValueError(status["message"])
                if status["daily_used"] >= status["daily_limit"]:
                    raise ValueError(status["message"])
                # Older campaigns can have a local timestamp while push_events is empty.
                if not status.get("last_manual_push_at"):
                    previous = old_stamp or campaign.get("started_at")
                    if previous:
                        try:
                            last_dt = datetime.fromisoformat(str(previous))
                            if last_dt.tzinfo is None: last_dt = last_dt.replace(tzinfo=timezone.utc)
                            remaining = max(0, math.ceil((last_dt + timedelta(minutes=cooldown_minutes) - now).total_seconds()))
                            if remaining > 0: raise ValueError(f"Your {plan.title()} plan allows one manual launch/push every {cooldown_minutes} minutes. Try again in about {max(1, math.ceil(remaining/60))} minute(s).")
                        except ValueError as exc:
                            if "allows one manual" in str(exc): raise
            else:
                previous = old_stamp or campaign.get("started_at")
                if previous:
                    try:
                        last_dt = datetime.fromisoformat(str(previous))
                        if last_dt.tzinfo is None: last_dt = last_dt.replace(tzinfo=timezone.utc)
                        remaining = max(0, math.ceil((last_dt + timedelta(minutes=cooldown_minutes) - now).total_seconds()))
                        if remaining > 0: raise ValueError(f"Your {plan.title()} plan allows one manual push every {cooldown_minutes} minutes. Try again in about {max(1, math.ceil(remaining/60))} minute(s).")
                    except ValueError as exc:
                        if "allows one manual" in str(exc): raise
            # Reserve the slot before sending anything. Parallel requests now observe the reservation.
            await db.execute("UPDATE campaigns SET last_manual_push_at=? WHERE id=?", (now.isoformat(), campaign_id))
        else:
            await db.execute("UPDATE campaigns SET last_auto_publish_at=? WHERE id=?", (now.isoformat(), campaign_id))

        try:
            selected = await select_partner_guilds(bot, source_guild, int(campaign.get("requested_reach") or 0), randomize=(campaign.get("kind") == "private"))
            posted = await render_and_post_campaign(bot, campaign, source_guild, selected)
            await finalize_campaign_media(campaign, posted)
            total = 0
            for target, channel, message, audience in posted:
                total += audience
                await db.execute("INSERT INTO placements (campaign_id,source_guild_id,target_guild_id,message_id,target_channel_id,target_channel_name,target_audience,combined_audience,posted_at) VALUES (?,?,?,?,?,?,?,?,?)", (campaign_id, str(source_guild.id), str(target.id), str(message.id), str(channel.id), channel.name, audience, (source_guild.member_count or 0)+audience, db.now_iso()))
            if not posted:
                raise ValueError("No eligible partner servers are currently available for another push.")
            if not automatic and campaign.get("kind") != "private":
                await _record_push_event(campaign, source_guild, "manual", now.isoformat())
            elif automatic and campaign.get("kind") != "private":
                await _record_push_event(campaign, source_guild, "automatic", now.isoformat())
            return {"campaign_id": campaign_id, "partner_count": len(posted), "target_audience": total}
        except Exception:
            # Only release the cooldown slot when no successful republish occurred.
            await db.execute(f"UPDATE campaigns SET {field}=? WHERE id=?", (old_stamp, campaign_id))
            raise


async def release_autopublish_assets_to_discord(bot: discord.Client, campaign_id: int) -> None:
    """Turn off persistent MAX source media while keeping manual-push images."""
    campaign = await db.execute("SELECT * FROM campaigns WHERE id=?", (int(campaign_id),), fetch=True)
    if not campaign:
        return
    raw_urls = campaign.get("image_urls") or "[]"
    try:
        old_urls = json.loads(raw_urls) if isinstance(raw_urls, str) else list(raw_urls)
    except Exception:
        old_urls = []
    if not old_urls and campaign.get("image_url"):
        old_urls = [campaign["image_url"]]
    discord_urls: list[str] = []
    placements = await db.execute("SELECT * FROM placements WHERE campaign_id=? ORDER BY posted_at ASC", (int(campaign_id),), fetchall=True)
    for placement in placements or []:
        try:
            guild = bot.get_guild(int(placement["target_guild_id"]))
            channel = guild.get_channel(int(placement["target_channel_id"])) if guild else None
            if not isinstance(channel, discord.TextChannel):
                continue
            message = await channel.fetch_message(int(placement["message_id"]))
            for attachment in getattr(message, "attachments", []) or []:
                filename = str(getattr(attachment, "filename", "") or "")
                url = str(getattr(attachment, "url", "") or "")
                if filename.startswith("ad-gallery-") and url.startswith("https://") and url not in discord_urls:
                    discord_urls.append(url)
            if discord_urls:
                break
        except (discord.HTTPException, discord.NotFound, ValueError):
            continue
    await db.execute("UPDATE campaigns SET auto_publish=0,image_url=?,image_urls=? WHERE id=?", (discord_urls[0] if discord_urls else None, json.dumps(discord_urls), int(campaign_id)))
    await delete_uploaded_assets(old_urls)


async def stop_campaign(bot: discord.Client, campaign_id: int, source_guild_id: str) -> bool:
    campaign=await db.execute("SELECT * FROM campaigns WHERE id=? AND guild_id=?", (campaign_id,source_guild_id), fetch=True)
    if not campaign or campaign["status"] != "active":
        return False
    placements=await db.execute("SELECT * FROM placements WHERE campaign_id=? AND removed_at IS NULL", (campaign_id,), fetchall=True)
    for placement in placements:
        try:
            guild=bot.get_guild(int(placement["target_guild_id"]))
            if guild:
                channel=guild.get_channel(int(placement["target_channel_id"]))
                if isinstance(channel,discord.TextChannel):
                    message=await channel.fetch_message(int(placement["message_id"]))
                    await message.delete()
        except (discord.HTTPException,discord.NotFound,ValueError):
            pass
        await db.execute("UPDATE placements SET removed_at=? WHERE id=?", (db.now_iso(),placement["id"]))
    await db.execute("UPDATE campaigns SET status='stopped',stopped_at=? WHERE id=?", (db.now_iso(),campaign_id))
    # A stopped campaign cannot be pushed or auto-published again. Delete its
    # source uploads and Discord attachment references instead of retaining media.
    await cleanup_campaign_media(campaign)
    return True


async def choose_private_source_guild(bot: discord.Client) -> discord.Guild | None:
    """Choose an internal routing guild for Private Ads. The user never selects it.

    Private Ads are distributed to random eligible partner servers; the routing
    guild is only a database anchor because the legacy campaign schema requires
    a guild id.
    """
    candidates=[]
    for guild in bot.guilds:
        if not is_eligible_guild(guild):
            continue
        row=await db.execute("SELECT * FROM guilds WHERE id=?",(str(guild.id),),fetch=True)
        if not row or not row.get("enabled") or not row.get("ad_channel_id"):
            continue
        channel=guild.get_channel(int(row["ad_channel_id"]))
        if channel and channel_readiness(guild,channel)["ready"]:
            candidates.append(guild)
    return random.choice(candidates) if candidates else None


async def private_network_capacity(bot: discord.Client) -> int:
    total=0
    for guild in bot.guilds:
        if not is_eligible_guild(guild):
            continue
        row=await db.execute("SELECT * FROM guilds WHERE id=?",(str(guild.id),),fetch=True)
        if not row or not row.get("enabled") or not row.get("ad_channel_id"):
            continue
        channel=guild.get_channel(int(row["ad_channel_id"]))
        if channel and channel_readiness(guild,channel)["ready"]:
            total += guild.member_count or 0
    return total


def private_ad_price_cents(reach: int, base: int, per_100: int) -> int:
    return base + max(0, math.ceil(max(1,reach)/100))*per_100
