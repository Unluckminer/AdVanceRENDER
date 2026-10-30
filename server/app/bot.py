from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Optional
import discord
from discord import app_commands
from discord.ext import commands, tasks

from .config import BOT_NAME, DISCORD_CLIENT_ID, DIAMOND_PRICE_CENTS, DIAMOND_MAX_REACH_MULTIPLIER, FREE_MAX_REACH_MULTIPLIER, GOLD_PRICE_CENTS, GOLD_MAX_REACH_MULTIPLIER, MAX_PRICE_CENTS, MAX_MAX_REACH_MULTIPLIER, MIN_MEMBERS, WEB_BASE_URL, get_discord_token
from .db import execute, now_iso
from .services import (
    configure_admin_role, configure_channel, get_user_plan, is_ad_admin, is_eligible_guild, is_manager,
    private_ad_price_cents, start_campaign, stop_campaign, upsert_guild, create_campaign,
    channel_readiness, format_channel_readiness_error, republish_campaign,
    default_creative_layout, normalize_creative_layout, CREATIVE_LAYOUT_LABELS, get_manual_publish_status, AdReportView,
    release_autopublish_assets_to_discord,
)
from .media import delete_uploaded_assets, redact_private_order_payload


def _reach_label(value: float) -> str:
    return f"{float(value):g}×"


class AdVanceBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = os.getenv("DISCORD_ENABLE_MEMBERS_INTENT", "0").strip().lower() in {"1", "true", "yes", "on"}
        intents.presences = os.getenv("DISCORD_ENABLE_PRESENCE_INTENT", "0").strip().lower() in {"1", "true", "yes", "on"}
        super().__init__(command_prefix="!advance ", intents=intents)
        self.sync_lock=asyncio.Lock()

    async def setup_hook(self):
        # Re-register the persistent report button so reports keep working after restarts.
        self.add_view(AdReportView())
        await self.tree.sync()
        self.refresh_guilds.start()
        self.process_pending.start()
        self.process_auto_publish.start()
        self.cleanup_expired_uploads.start()

    @tasks.loop(minutes=10)
    async def process_auto_publish(self):
        from datetime import datetime, timedelta, timezone
        rows = await execute("SELECT id,guild_id,creator_user_id,last_auto_publish_at,started_at FROM campaigns WHERE status='active' AND plan='max' AND auto_publish=1", fetchall=True)
        now = datetime.now(timezone.utc)
        for row in rows:
            guild = self.get_guild(int(row["guild_id"]))
            if not guild:
                continue
            try:
                if await get_user_plan(str(row.get("creator_user_id") or "")) != "max":
                    await release_autopublish_assets_to_discord(self, int(row["id"]))
                    continue
                # A new campaign should not immediately auto-publish a second
                # time. Count the initial launch timestamp as the beginning of
                # the first three-hour interval when no automated push exists yet.
                stamps = []
                for last_value in (row.get("last_auto_publish_at"), row.get("started_at")):
                    if not last_value:
                        continue
                    try:
                        parsed = datetime.fromisoformat(last_value)
                        if parsed.tzinfo is None:
                            parsed = parsed.replace(tzinfo=timezone.utc)
                        stamps.append(parsed)
                    except (TypeError, ValueError):
                        continue
                last = max(stamps) if stamps else None
                if last and last > now - timedelta(hours=3):
                    continue
                if not last:
                    await execute("UPDATE campaigns SET last_auto_publish_at=? WHERE id=? AND last_auto_publish_at IS NULL", (now.isoformat(), row["id"]))
                    continue
                await republish_campaign(self, int(row["id"]), guild, automatic=True)
            except Exception as exc:
                print(f"[AdVance] Auto-publish campaign #{row['id']} skipped: {exc}")

    @process_auto_publish.before_loop
    async def before_auto_publish(self):
        await self.wait_until_ready()

    @tasks.loop(hours=1)
    async def cleanup_expired_uploads(self):
        # Temporary Private Ad checkout uploads and failed MAX setup uploads are
        # removed automatically. Active MAX AutoPublish media has no expiry.
        try:
            now = now_iso()
            await execute(
                "DELETE FROM uploaded_images WHERE expires_at IS NOT NULL AND expires_at<=?",
                (now,),
            )
            from datetime import datetime, timedelta, timezone
            cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
            stale_orders = await execute(
                "SELECT id,image_urls FROM private_orders WHERE campaign_id IS NULL AND status IN ('pending','creating_checkout','checkout_failed','payment_failed','expired') AND created_at<=?",
                (cutoff,), fetchall=True,
            )
            for order in stale_orders or []:
                try:
                    old_urls = json.loads(order.get("image_urls") or "[]")
                except Exception:
                    old_urls = []
                await delete_uploaded_assets(old_urls)
                await redact_private_order_payload(int(order["id"]))
                await execute("UPDATE private_orders SET status='expired' WHERE id=? AND campaign_id IS NULL", (order["id"],))
        except Exception as exc:
            print(f"[AdVance] Temporary media cleanup failed: {type(exc).__name__}: {exc}")

    @cleanup_expired_uploads.before_loop
    async def before_cleanup_expired_uploads(self):
        await self.wait_until_ready()

    async def on_ready(self):
        print(f"{BOT_NAME} online as {self.user} ({self.user.id})")
        print(f"Connected to {len(self.guilds)} Discord servers.")
        if DISCORD_CLIENT_ID and str(self.user.id) != str(DISCORD_CLIENT_ID):
            print(f"[AdVance] WARNING: DISCORD_CLIENT_ID={DISCORD_CLIENT_ID} does not match the running bot ID {self.user.id}. Use credentials from the same Discord Application.")
        for guild in self.guilds:
            await upsert_guild(guild)

    async def on_guild_join(self, guild):
        await upsert_guild(guild)

    async def on_guild_remove(self, guild):
        await execute("UPDATE guilds SET enabled=0,ad_channel_id=NULL,ad_channel_name=NULL,updated_at=? WHERE id=?", (now_iso(),str(guild.id)))

    @tasks.loop(minutes=10)
    async def refresh_guilds(self):
        for guild in self.guilds:
            await upsert_guild(guild)

    @tasks.loop(seconds=45)
    async def process_pending(self):
        # Recover paid Private Ad orders if Stripe delivered its event while the
        # bot was not connected. The helper re-verifies every session with Stripe.
        try:
            from .web import retry_paid_private_orders
            await retry_paid_private_orders(limit=5)
        except Exception as exc:
            print(f"[AdVance] Paid Private Ad recovery pass failed: {type(exc).__name__}: {exc}")
        rows=await execute("SELECT c.*,g.id AS gid FROM campaigns c JOIN guilds g ON g.id=c.guild_id WHERE c.status='ready' AND c.payment_status IN ('paid','free') ORDER BY c.id LIMIT 10", fetchall=True)
        for campaign in rows:
            guild=self.get_guild(int(campaign["gid"]))
            if not guild:
                continue
            try:
                await start_campaign(self,campaign["id"],guild)
            except Exception as exc:
                # Do not consume a free Private Ad forever when dispatching fails.
                if campaign.get("kind") == "private" and campaign.get("payment_status") == "free":
                    await execute("UPDATE subscriptions SET private_ads_used=CASE WHEN private_ads_used>0 THEN private_ads_used-1 ELSE 0 END,updated_at=? WHERE discord_user_id=?",(now_iso(),campaign.get("creator_user_id")))
                    await execute("UPDATE campaigns SET status='failed',stopped_at=? WHERE id=?",(now_iso(),campaign["id"]))
                print(f"[AdVance] Pending campaign {campaign['id']} failed: {exc}")


bot=AdVanceBot()
class RelayInteractionResponseAdapter:
    """Makes existing command handlers work after Wispbyte already sent the initial defer."""
    def __init__(self, interaction):
        self._interaction = interaction
        self._real = None

    def is_done(self):
        return True

    @property
    def type(self):
        return getattr(self._real, "type", None)

    async def send_message(self, *args, **kwargs):
        kwargs.setdefault("ephemeral", True)
        return await self._interaction.followup.send(*args, **kwargs)

    async def defer(self, *args, **kwargs):
        return None

    async def send_modal(self, modal):
        # A modal can only be opened as the initial response. Wispbyte handles
        # the two modal-opening commands itself; this is only a safety fallback.
        if self._interaction.extras.get("wispbyte_modal_opened"):
            return None
        return await self._interaction.followup.send(
            "Please continue this action on the AdVance website.", ephemeral=True
        )


async def require_relay_followup(interaction, content=None, **kwargs):
    """Convenience for relay-only handlers that already received a defer."""
    return await interaction.followup.send(content=content, **kwargs)


def require_guild(interaction):
    return interaction.guild is not None and isinstance(interaction.user,discord.Member)


async def require_manager(interaction):
    if not require_guild(interaction):
        await interaction.response.send_message("Use this command inside a server.", ephemeral=True); return False
    if not is_manager(interaction.user):
        await interaction.response.send_message("Only the server owner or a member with Manage Server can use this setup command.", ephemeral=True); return False
    if not is_eligible_guild(interaction.guild):
        await interaction.response.send_message(f"Your server needs at least {MIN_MEMBERS} members.", ephemeral=True); return False
    return True


@app_commands.command(name="set-up", description="Configure the AdVance ad channel and server admin role")
@app_commands.describe(channel="The public advertising channel", admin_role="Role allowed to create and manage ads")
async def set_up(interaction, channel: discord.TextChannel, admin_role: discord.Role):
    if not await require_manager(interaction): return
    try:
        await configure_channel(interaction.guild, channel)
        await configure_admin_role(interaction.guild, admin_role)
    except ValueError as exc:
        await interaction.response.send_message(f"❌ {exc}", ephemeral=True); return
    check=channel_readiness(interaction.guild,channel)
    status="READY" if check["ready"] and is_eligible_guild(interaction.guild) else "NEEDS ATTENTION"
    details="All live checks passed." if status=="READY" else ("; ".join(check["problems"]) or f"The server needs at least {MIN_MEMBERS} members.")
    await interaction.response.send_message(
        f"✅ **AdVance setup saved.**\nAd channel: {channel.mention}\nAdVance admin role: **{admin_role.name}**\nStatus: **{status}**\n{details}",
        ephemeral=True,
    )


@app_commands.command(name="ad-adchannel", description="Set the dedicated channel where AdVance posts ads")
@app_commands.describe(channel="The server's dedicated advertising channel")
async def ad_adchannel(interaction, channel: discord.TextChannel):
    if not await require_manager(interaction): return
    try:
        await configure_channel(interaction.guild,channel)
    except ValueError as exc:
        await interaction.response.send_message(str(exc), ephemeral=True); return
    check=channel_readiness(interaction.guild,channel)
    status="READY" if check["ready"] and is_eligible_guild(interaction.guild) else "NEEDS ATTENTION"
    await interaction.response.send_message(f"✅ Ad channel saved: {channel.mention}. Status: **{status}**" + (f"\n{'; '.join(check['problems'])}" if check["problems"] else ""), ephemeral=True)


@app_commands.command(name="ad-adminrole", description="Set the role required to create AdVance ads")
@app_commands.describe(role="Role whose members may create ads")
async def ad_adminrole(interaction, role: discord.Role):
    if not await require_manager(interaction): return
    try:
        await configure_admin_role(interaction.guild,role)
    except ValueError as exc:
        await interaction.response.send_message(str(exc), ephemeral=True); return
    await interaction.response.send_message(f"✅ Ad creation role set to **{role.name}**.", ephemeral=True)


async def _ad_reply(interaction, content: str):
    """Send an error/result correctly for both direct and relay-deferred interactions."""
    try:
        already_done = interaction.response.is_done()
    except Exception:
        already_done = True
    if already_done:
        return await interaction.followup.send(content, ephemeral=True)
    return await interaction.response.send_message(content, ephemeral=True)


class CreativeSettingsModal(discord.ui.Modal):
    """Only inherited Gold branding/text controls and MAX destination URLs are exposed."""
    def __init__(self, parent_view, advanced: bool = False):
        self.parent_view = parent_view
        self.advanced = advanced
        self.plan = str(parent_view.plan).lower()
        self.creative = parent_view.creative
        if advanced:
            super().__init__(title="MAX destination links", timeout=300)
            if self.plan != "max":
                # The view only offers this modal for MAX. Keep a defensive guard here too.
                raise ValueError("Custom destination links are available to MAX only.")
            self.cta_url = discord.ui.TextInput(label="Main button URL (MAX only)", default=str(self.creative.get("cta_url") or "")[:200], max_length=200, required=False, placeholder="https://…")
            self.visit_url = discord.ui.TextInput(label="Visit server URL (MAX only)", default=str(self.creative.get("visit_server_url") or "")[:200], max_length=200, required=False, placeholder="https://…")
            self.friend_url = discord.ui.TextInput(label="Add friend URL (MAX only)", default=str(self.creative.get("add_friend_url") or "")[:200], max_length=200, required=False, placeholder="https://…")
            for field in (self.cta_url, self.visit_url, self.friend_url):
                self.add_item(field)
        else:
            super().__init__(title="Brand & text settings", timeout=300)
            fields = [
                discord.ui.TextInput(label="Custom badge (Gold+)", default=str(self.creative.get("badge") or "")[:28], max_length=28, required=False, placeholder="e.g. NEW / EVENT"),
                discord.ui.TextInput(label="Accent color HEX (Gold+)", default=str(self.creative.get("accent_color") or "#635BFF")[:7], max_length=7, required=False),
                discord.ui.TextInput(label="Text size 90–120% (e.g. 1.1)", default=str(self.creative.get("text_scale") or "1.0"), max_length=5, required=True),
                discord.ui.TextInput(label="Bold keywords (Gold+)", default=str(self.creative.get("bold_words") or "")[:240], max_length=240, required=False, placeholder="Comma-separated words"),
            ]
            self.badge, self.accent, self.scale, self.bold = fields
            for field in fields:
                self.add_item(field)

    async def on_submit(self, interaction: discord.Interaction):
        parent = self.parent_view
        if interaction.user.id != parent.owner_id:
            return await interaction.response.send_message("This editor belongs to the user who opened it.", ephemeral=True)
        creative = parent.creative
        if self.advanced:
            if self.plan != "max":
                return await interaction.response.send_message("Custom destination links are available to MAX only.", ephemeral=True)
            creative["cta_url"] = str(self.cta_url.value or "").strip()
            creative["visit_server_url"] = str(self.visit_url.value or "").strip()
            creative["add_friend_url"] = str(self.friend_url.value or "").strip()
        else:
            badge = str(self.badge.value or "").strip()
            accent = str(self.accent.value or "").strip() or "#635BFF"
            try:
                scale = float(str(self.scale.value or "1.0").strip())
            except ValueError:
                return await interaction.response.send_message("Text size must be a number between 0.9 and 1.2 (for example 1.1).", ephemeral=True)
            bold_words = str(self.bold.value or "").strip()
            if self.plan == "free" and (badge or accent.lower() != "#635bff" or bold_words or abs(scale - 1.0) > 0.001):
                return await interaction.response.send_message("Branding and text controls require Gold or higher.", ephemeral=True)
            if not 0.9 <= scale <= 1.2:
                return await interaction.response.send_message("Gold and higher support overall text size from 90% to 120%; Diamond/MAX per-element sizes are set in the poster editor.", ephemeral=True)
            if not re.fullmatch(r"#[0-9A-Fa-f]{6}", accent):
                return await interaction.response.send_message("Accent color must be a HEX value like #635BFF.", ephemeral=True)
            creative.update({"badge": badge, "accent_color": accent, "text_scale": scale, "bold_words": bold_words})
        creative["button_color"] = "#635BFF"
        creative["ad_layout"] = "classic"
        creative["italic_words"] = ""
        creative["creative_layout"] = parent.creative_layout
        await interaction.response.send_message("Creative settings saved. Refresh the preview to see the changes.", ephemeral=True)
        if parent.message:
            try:
                await parent.message.edit(content=parent.status_text(), view=parent)
            except Exception:
                pass


class LayoutCoordinatesModal(discord.ui.Modal):
    def __init__(self, parent_view):
        super().__init__(title=f"Position: {CREATIVE_LAYOUT_LABELS[parent_view.selected_element]}", timeout=300)
        self.parent_view = parent_view
        item = parent_view.creative_layout[parent_view.selected_element]
        self.x_value = discord.ui.TextInput(label="X position (0–100%)", default=f"{item['x']:.1f}", max_length=6, required=True)
        self.y_value = discord.ui.TextInput(label="Y position (0–100%)", default=f"{item['y']:.1f}", max_length=6, required=True)
        self.width_value = discord.ui.TextInput(label="Width (2–100%)", default=f"{item['w']:.1f}", max_length=6, required=True)
        self.height_value = discord.ui.TextInput(label="Height (0.5–100%)", default=f"{item['h']:.1f}", max_length=6, required=True)
        for field in (self.x_value, self.y_value, self.width_value, self.height_value):
            self.add_item(field)

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.user.id != self.parent_view.owner_id:
            return await interaction.response.send_message("This creative editor belongs to the user who opened it.", ephemeral=True)
        try:
            item = self.parent_view.creative_layout[self.parent_view.selected_element]
            item.update({"x": float(self.x_value.value), "y": float(self.y_value.value), "w": float(self.width_value.value), "h": float(self.height_value.value)})
            self.parent_view.creative_layout = normalize_creative_layout(self.parent_view.creative_layout, self.parent_view.plan, self.parent_view.layout_preset)
        except (ValueError, TypeError) as exc:
            return await interaction.response.send_message(f"Invalid layout values. Use numbers from 0–100 for X/Y, 2–100 for width and 0.5–100 for height. {exc}", ephemeral=True)
        await interaction.response.send_message("Coordinates updated in your creative editor.", ephemeral=True)
        if self.parent_view.message:
            await self.parent_view.message.edit(content=self.parent_view.status_text(), view=self.parent_view)


class AdCreateLayoutView(discord.ui.View):
    """Discord-native positioning editor. Discord has no drag canvas, so each element is positioned using select/buttons and exact percentage coordinates."""
    def __init__(self, owner_id: int, plan: str, values: dict, attachments, source_guild, bot):
        super().__init__(timeout=900)
        self.owner_id = owner_id
        self.plan = plan
        self.values = values
        self.attachments = attachments
        self.source_guild = source_guild
        self.bot = bot
        self.creative = self.values.setdefault("creative_options", {})
        self.layout_preset = "classic"
        existing = self.creative.get("creative_layout") or default_creative_layout(self.layout_preset)
        self.creative_layout = normalize_creative_layout(existing, plan, self.layout_preset, reject_locked=False)
        self.selected_element = "title"
        self.message = None

        select = discord.ui.Select(
            placeholder="Choose an element to position or hide…",
            min_values=1, max_values=1, row=0,
            options=[discord.SelectOption(label=label, value=key, description=f"Adjust {label.lower()} position, size and visibility", default=(key == self.selected_element)) for key, label in CREATIVE_LAYOUT_LABELS.items()]
        )
        async def choose(interaction: discord.Interaction):
            if not await self._owner(interaction): return
            self.selected_element = select.values[0]
            for option in select.options:
                option.default = option.value == self.selected_element
            await interaction.response.edit_message(content=self.status_text(), view=self)
        select.callback = choose
        self.add_item(select)

        for label, dx, dy in (("←", -5, 0), ("→", 5, 0), ("↑", 0, -5), ("↓", 0, 5)):
            button = discord.ui.Button(label=label, style=discord.ButtonStyle.secondary, row=1, custom_id=f"creative_move_{label}_{owner_id}")
            async def move(interaction: discord.Interaction, dx=dx, dy=dy):
                if not await self._owner(interaction): return
                item = self.creative_layout[self.selected_element]
                item["x"] = max(0.0, min(100.0 - item["w"], item["x"] + dx))
                item["y"] = max(0.0, min(100.0 - item["h"], item["y"] + dy))
                await interaction.response.edit_message(content=self.status_text(), view=self)
            button.callback = move
            self.add_item(button)

        for label, action, delta in (("Element size −", "size", -2.5), ("Element size +", "size", 2.5), ("Element font −", "font", -0.1), ("Element font +", "font", 0.1)):
            button = discord.ui.Button(label=label, style=discord.ButtonStyle.secondary, row=2)
            async def resize(interaction: discord.Interaction, action=action, delta=delta):
                if not await self._owner(interaction): return
                item = self.creative_layout[self.selected_element]
                if action == "font":
                    item["font_scale"] = max(0.5, min(2.0, float(item.get("font_scale", 1.0)) + delta))
                else:
                    item["w"] = max(2.0, min(100.0, item["w"] + delta))
                    item["h"] = max(0.5, min(100.0, item["h"] + delta))
                    item["x"] = min(item["x"], 100.0-item["w"])
                    item["y"] = min(item["y"], 100.0-item["h"])
                await interaction.response.edit_message(content=self.status_text(), view=self)
            button.callback = resize
            self.add_item(button)

        if self.plan == "max":
            advanced_settings = discord.ui.Button(label="MAX destination links", style=discord.ButtonStyle.secondary, row=2)
            async def open_advanced_settings(interaction: discord.Interaction):
                if not await self._owner(interaction): return
                await interaction.response.send_modal(CreativeSettingsModal(self, advanced=True))
            advanced_settings.callback = open_advanced_settings
            self.add_item(advanced_settings)

        hide = discord.ui.Button(label="Hide / Show", style=discord.ButtonStyle.secondary, row=3)
        async def toggle(interaction: discord.Interaction):
            if not await self._owner(interaction): return
            item = self.creative_layout[self.selected_element]
            item["visible"] = not item["visible"]
            await interaction.response.edit_message(content=self.status_text(), view=self)
        hide.callback = toggle
        self.add_item(hide)

        exact = discord.ui.Button(label="Set exact position…", style=discord.ButtonStyle.secondary, row=3)
        async def exact_position(interaction: discord.Interaction):
            if not await self._owner(interaction): return
            await interaction.response.send_modal(LayoutCoordinatesModal(self))
        exact.callback = exact_position
        self.add_item(exact)

        reset = discord.ui.Button(label="Reset layout", style=discord.ButtonStyle.secondary, row=3)
        async def reset_layout(interaction: discord.Interaction):
            if not await self._owner(interaction): return
            self.creative_layout = default_creative_layout(self.layout_preset)
            await interaction.response.edit_message(content=self.status_text(), view=self)
        reset.callback = reset_layout
        self.add_item(reset)

        brand_settings = discord.ui.Button(label="Brand & text settings", style=discord.ButtonStyle.secondary, row=3)
        async def open_brand_settings(interaction: discord.Interaction):
            if not await self._owner(interaction): return
            await interaction.response.send_modal(CreativeSettingsModal(self, advanced=False))
        brand_settings.callback = open_brand_settings
        self.add_item(brand_settings)

        preview = discord.ui.Button(label="Refresh visual preview", style=discord.ButtonStyle.primary, row=3)
        async def refresh_visual_preview(interaction: discord.Interaction):
            if not await self._owner(interaction): return
            await interaction.response.defer(ephemeral=True, thinking=True)
            try:
                card = await self.render_preview()
                if self.message:
                    await self.message.edit(content=self.status_text(), attachments=[discord.File(card, filename="advance-preview.png")], view=self)
                await interaction.followup.send("Preview refreshed with the current layout.", ephemeral=True)
            except Exception as exc:
                await interaction.followup.send(f"Could not refresh preview: {type(exc).__name__}. Your layout controls are still available; try again or publish when ready.", ephemeral=True)
        preview.callback = refresh_visual_preview
        self.add_item(preview)

        if self.plan == "max":
            auto_button = discord.ui.Button(
                label="Auto-publish: ON" if self.creative.get("auto_publish") else "Auto-publish: OFF",
                style=discord.ButtonStyle.secondary, row=4,
            )
            async def toggle_auto_publish(interaction: discord.Interaction):
                if not await self._owner(interaction): return
                self.creative["auto_publish"] = not bool(self.creative.get("auto_publish"))
                auto_button.label = "Auto-publish: ON" if self.creative["auto_publish"] else "Auto-publish: OFF"
                await interaction.response.edit_message(content=self.status_text(), view=self)
            auto_button.callback = toggle_auto_publish
            self.add_item(auto_button)

        publish = discord.ui.Button(label="Create & publish ad", style=discord.ButtonStyle.success, row=4)
        async def publish_ad(interaction: discord.Interaction):
            if not await self._owner(interaction): return
            self.creative["creative_layout"] = self.creative_layout
            self.values["_layout_editor_done"] = True
            self.stop()
            await interaction.response.defer(ephemeral=True, thinking=True)
            for child in self.children:
                child.disabled = True
            try:
                await self.message.edit(view=self)
            except Exception:
                pass
            await _create_ad_from_modal(interaction, self.values, self.attachments, bypass_layout_editor=True)
        publish.callback = publish_ad
        self.add_item(publish)

    async def render_preview(self):
        """Render a preview from the same artwork renderer used for published Discord ads."""
        creative = self.values.get("creative_options") or {}
        urls = []
        for attachment in (self.attachments or []):
            url = attachment.get("url") if isinstance(attachment, dict) else getattr(attachment, "url", None)
            if url: urls.append(str(url))
        campaign = {
            "creator_user_id": str(self.owner_id), "plan": self.plan, "kind": "network",
            "badge": (creative.get("badge") or "").strip() or None,
            "title": self.values.get("headline") or "Your headline",
            "description": self.values.get("text") or "Your ad text",
            "image_urls": json.dumps(urls), "image_url": urls[0] if urls else None,
            "accent_color": creative.get("accent_color") or "#635BFF",
            "button_color": creative.get("button_color") or "#635BFF",
            "cta_label": creative.get("cta_label") or "Join Server",
            "cta_url": creative.get("cta_url") or None,
            "visit_server_url": creative.get("visit_server_url") or None,
            "add_friend_url": creative.get("add_friend_url") or None,
            "ad_layout": self.layout_preset,
            "text_scale": float(creative.get("text_scale") or 1.0),
            "bold_words": json.dumps([w.strip() for w in str(creative.get("bold_words") or "").split(",") if w.strip()]),
            "italic_words": json.dumps([w.strip() for w in str(creative.get("italic_words") or "").split(",") if w.strip()]),
            "creative_layout": self.creative_layout,
            "requested_reach": int(str(self.values.get("reach") or "1").replace(",", "") or 1),
        }
        return await _render_ad_card(campaign, self.source_guild, self.bot)

    async def _owner(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This creative editor belongs to the user who opened it.", ephemeral=True)
            return False
        return True

    def status_text(self):
        item = self.creative_layout[self.selected_element]
        state = "visible" if item["visible"] else "hidden"
        return (
            f"**AdVance Creative Studio · {self.plan.upper()}**\n"
            "**Layout** — select one element, then move, resize, adjust its font or hide it.\n"
            "**Styling** — use Brand & text settings for inherited Gold branding/text. MAX additionally has destination URL controls; Diamond customization is handled in this editor.\n\n"
            f"**Selected element:** {CREATIVE_LAYOUT_LABELS[self.selected_element]} · **{state}**\n"
            f"Position `{item['x']:.1f}% / {item['y']:.1f}%` · Size `{item['w']:.1f}% × {item['h']:.1f}%` · Font `{float(item.get('font_scale',1.0))*100:.0f}%`\n"
            "Refresh preview before publishing. This uses the same renderer as the final Discord ad."
        )


class BasicAdCreateView(discord.ui.View):
    """Small Free/Gold creator panel: only plan-eligible settings, one preview and one publish action."""
    def __init__(self, owner_id: int, plan: str, values: dict, attachments, source_guild, bot):
        super().__init__(timeout=900)
        self.owner_id = owner_id
        self.plan = str(plan or "free").lower()
        self.values = values
        self.attachments = attachments
        self.source_guild = source_guild
        self.bot = bot
        self.creative = self.values.setdefault("creative_options", {})
        self.layout_preset = "classic"
        self.creative_layout = default_creative_layout("classic")
        self.message = None

        if self.plan == "gold":
            settings = discord.ui.Button(label="Brand & text settings", style=discord.ButtonStyle.secondary, row=0)
            async def open_settings(interaction: discord.Interaction):
                if not await self._owner(interaction): return
                await interaction.response.send_modal(CreativeSettingsModal(self, advanced=False))
            settings.callback = open_settings
            self.add_item(settings)

        preview = discord.ui.Button(label="Refresh preview", style=discord.ButtonStyle.primary, row=0)
        async def refresh(interaction: discord.Interaction):
            if not await self._owner(interaction): return
            await interaction.response.defer(ephemeral=True, thinking=True)
            try:
                artwork = await self.render_preview()
                if self.message:
                    await self.message.edit(content=self.status_text(), attachments=[discord.File(artwork, filename="advance-preview.png")], view=self)
                await interaction.followup.send("Preview refreshed with your current settings.", ephemeral=True)
            except Exception as exc:
                print(f"[AdVance] Basic creative preview failed: {type(exc).__name__}: {exc}")
                await interaction.followup.send("The preview could not be refreshed. Your ad is unchanged; try again before publishing.", ephemeral=True)
        preview.callback = refresh
        self.add_item(preview)

        publish = discord.ui.Button(label="Create & publish ad", style=discord.ButtonStyle.success, row=1)
        async def publish_ad(interaction: discord.Interaction):
            if not await self._owner(interaction): return
            self.creative["creative_layout"] = self.creative_layout
            self.values["_layout_editor_done"] = True
            self.stop()
            await interaction.response.defer(ephemeral=True, thinking=True)
            for child in self.children:
                child.disabled = True
            try:
                if self.message:
                    await self.message.edit(view=self)
            except Exception:
                pass
            await _create_ad_from_modal(interaction, self.values, self.attachments, bypass_layout_editor=True)
        publish.callback = publish_ad
        self.add_item(publish)

    async def _owner(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This editor belongs to the user who opened it.", ephemeral=True)
            return False
        return True

    def status_text(self):
        if self.plan == "gold":
            features = "Gold: custom badge/accent, bold keywords and 90–120% text size."
        else:
            features = "Free: standard layout and buttons, one image."
        return f"**AdVance Creative Studio · {self.plan.upper()}**\n{features}\nRefresh the preview, then publish. Free element positioning is available with Diamond/MAX."

    async def render_preview(self):
        creative = self.creative
        urls = []
        for attachment in (self.attachments or []):
            url = attachment.get("url") if isinstance(attachment, dict) else getattr(attachment, "url", None)
            if url: urls.append(str(url))
        campaign = {
            "creator_user_id": str(self.owner_id), "plan": self.plan, "kind": "network",
            "badge": (creative.get("badge") or "").strip() or None,
            "title": self.values.get("headline") or "Your headline",
            "description": self.values.get("text") or "Your ad text",
            "image_urls": json.dumps(urls), "image_url": urls[0] if urls else None,
            "accent_color": creative.get("accent_color") or "#635BFF",
            "button_color": "#635BFF", "cta_label": "Join Server",
            "ad_layout": "classic", "text_scale": float(creative.get("text_scale") or 1.0),
            "bold_words": json.dumps([w.strip() for w in str(creative.get("bold_words") or "").split(",") if w.strip()]),
            "italic_words": "[]", "creative_layout": self.creative_layout,
            "requested_reach": int(str(self.values.get("reach") or "1").replace(",", "") or 1),
        }
        return await _render_ad_card(campaign, self.source_guild, self.bot)


class AdCreateModal(discord.ui.Modal, title="Create an AdVance poster"):
    """Only collect the three core fields in the modal. Creative options remain in the slash-command bar."""
    headline = discord.ui.TextInput(label="Headline", placeholder="Your poster headline", max_length=80, required=True)
    text = discord.ui.TextInput(label="Ad text", placeholder="Tell people why they should join", style=discord.TextStyle.paragraph, max_length=1000, required=True)
    reach = discord.ui.TextInput(label="Requested reach", placeholder="Example: 250", max_length=10, required=True)

    def __init__(self, attachments, creative_options=None):
        super().__init__(timeout=600)
        self.attachments = attachments
        self.creative_options = creative_options or {}

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        values = {
            "headline": str(self.headline.value or "").strip(),
            "text": str(self.text.value or "").strip(),
            "reach": str(self.reach.value or "").strip(),
            "creative_options": self.creative_options,
        }
        await _create_ad_from_modal(interaction, values, self.attachments)


async def _open_ad_create(interaction: discord.Interaction, image_values):
    """Shared entry point for /ad-create and /adcreate; keep the command bar intentionally small."""
    if not require_guild(interaction):
        return await _ad_reply(interaction, "Use this command inside a server.")
    row = await execute("SELECT * FROM guilds WHERE id=?", (str(interaction.guild.id),), fetch=True)
    if not row or not row.get("enabled") or not row.get("ad_channel_id"):
        return await _ad_reply(interaction, "Configure the server once with `/set-up` before creating ads.")
    if not is_ad_admin(interaction.user, row.get("admin_role_id")):
        return await _ad_reply(interaction, "You are not allowed to create ads. Use the configured AdVance admin role or server management permissions.")
    if not is_eligible_guild(interaction.guild):
        return await _ad_reply(interaction, f"Your server needs at least {MIN_MEMBERS} members.")
    channel = interaction.guild.get_channel(int(row["ad_channel_id"]))
    readiness_error = format_channel_readiness_error(interaction.guild, channel)
    if readiness_error:
        return await _ad_reply(interaction, readiness_error)

    attachments = [a for a in image_values if a is not None]
    plan = await get_user_plan(str(interaction.user.id))
    publish_status = await get_manual_publish_status(str(interaction.user.id), plan)
    if not publish_status["allowed"]:
        return await _ad_reply(interaction, f"⏳ {publish_status['message']} The cooldown also applies to launching a new ad, not only to pushing an existing one.")
    max_images = {"free": 1, "gold": 2, "diamond": 5, "max": 5}.get(plan, 1)
    if len(attachments) > max_images:
        return await _ad_reply(interaction, f"Your {plan.title()} plan allows up to {max_images} image(s) per ad.")
    if any(not str(a.content_type or "").lower().startswith("image/") for a in attachments):
        return await _ad_reply(interaction, "Only image attachments are allowed.")
    try:
        await interaction.response.send_modal(AdCreateModal(attachments, {}))
    except Exception as exc:
        print(f"[AdVance] Could not open ad creator modal: {type(exc).__name__}: {exc}")
        await _ad_reply(interaction, "The ad creation window could not be opened. Please run the command again.")


@app_commands.command(name="ad-create", description="Create an ad with a clean, tier-aware creative editor")
@app_commands.describe(
    image1="Optional image 1",
    image2="Optional image 2 (Gold+)",
    image3="Optional image 3 (Diamond/MAX)",
    image4="Optional image 4 (Diamond/MAX)",
    image5="Optional image 5 (Diamond/MAX)",
)
async def ad_create(
    interaction: discord.Interaction,
    image1: Optional[discord.Attachment] = None,
    image2: Optional[discord.Attachment] = None,
    image3: Optional[discord.Attachment] = None,
    image4: Optional[discord.Attachment] = None,
    image5: Optional[discord.Attachment] = None,
):
    await _open_ad_create(interaction, (image1, image2, image3, image4, image5))


@app_commands.command(name="adcreate", description="Create an ad with the AdVance creative editor")
@app_commands.describe(
    image1="Optional image 1",
    image2="Optional image 2 (Gold+)",
    image3="Optional image 3 (Diamond/MAX)",
    image4="Optional image 4 (Diamond/MAX)",
    image5="Optional image 5 (Diamond/MAX)",
)
async def adcreate(
    interaction: discord.Interaction,
    image1: Optional[discord.Attachment] = None,
    image2: Optional[discord.Attachment] = None,
    image3: Optional[discord.Attachment] = None,
    image4: Optional[discord.Attachment] = None,
    image5: Optional[discord.Attachment] = None,
):
    await _open_ad_create(interaction, (image1, image2, image3, image4, image5))


async def _create_ad_from_modal(interaction, values: dict, attachments, bypass_layout_editor: bool = False):
    if not require_guild(interaction):
        return await interaction.followup.send("Use this command inside a server.", ephemeral=True)
    row = await execute("SELECT * FROM guilds WHERE id=?", (str(interaction.guild.id),), fetch=True)
    if not row or not row.get("enabled") or not row.get("ad_channel_id"):
        return await interaction.followup.send("❌ Run `/set-up` once to configure an ad channel and admin role. A persistent database is needed to keep setup after wake-ups.", ephemeral=True)
    if not is_ad_admin(interaction.user, row.get("admin_role_id")):
        return await interaction.followup.send("❌ You are not allowed to create ads. Use the configured AdVance admin role or server management permissions.", ephemeral=True)
    if not is_eligible_guild(interaction.guild):
        return await interaction.followup.send(f"❌ Your server needs at least {MIN_MEMBERS} members.", ephemeral=True)
    channel = interaction.guild.get_channel(int(row["ad_channel_id"]))
    readiness_error = format_channel_readiness_error(interaction.guild, channel)
    if readiness_error:
        return await interaction.followup.send(readiness_error, ephemeral=True)

    try:
        requested = int(str(values.get("reach", "")).strip().replace(",", ""))
    except ValueError:
        return await interaction.followup.send("❌ Requested reach must be a positive whole number.", ephemeral=True)
    headline = str(values.get("headline", "")).strip()
    ad_text = str(values.get("text", "")).strip()
    if not 1 <= requested <= 2_147_483_647:
        return await interaction.followup.send("❌ Requested reach must be a positive whole number.", ephemeral=True)
    if not headline or len(headline) > 80:
        return await interaction.followup.send("❌ Headline must contain 1–80 characters.", ephemeral=True)
    if not ad_text or len(ad_text) > 1000:
        return await interaction.followup.send("❌ Ad text must contain 1–1,000 characters.", ephemeral=True)

    plan = await get_user_plan(str(interaction.user.id))
    publish_status = await get_manual_publish_status(str(interaction.user.id), plan)
    if not publish_status["allowed"]:
        return await interaction.followup.send(f"⏳ {publish_status['message']} Your ad has not been published.", ephemeral=True)
    image_urls = []
    for attachment in (attachments or []):
        if isinstance(attachment, dict):
            url = attachment.get("url")
            content_type = str(attachment.get("content_type") or "").lower()
        else:
            url = str(getattr(attachment, "url", "") or "")
            content_type = str(getattr(attachment, "content_type", "") or "").lower()
        if not url:
            continue
        if content_type and not content_type.startswith("image/"):
            return await interaction.followup.send("❌ Only image attachments are allowed.", ephemeral=True)
        image_urls.append(str(url))
    max_images = {"free": 1, "gold": 2, "diamond": 5, "max": 5}.get(plan, 1)
    if len(image_urls) > max_images:
        return await interaction.followup.send(f"❌ Your {plan.title()} plan allows a maximum of {max_images} images per ad.", ephemeral=True)

    # Premium choices are submitted through the slash-command bar, not hidden in
    # the modal. The modal is intentionally limited to Headline, Text and Reach.
    creative = values.setdefault("creative_options", {})
    accent = str(creative.get("accent_color") or "").strip() or "#635BFF"
    cta = str(creative.get("cta_label") or "").strip() or "Join Server"
    layout = "classic"
    try:
        text_scale = float(creative.get("text_scale") or 1.0)
    except (TypeError, ValueError):
        return await interaction.followup.send("❌ Text size must be a number between 0.9 and 1.2.", ephemeral=True)
    bold_raw = str(creative.get("bold_words") or "")
    bold_words = [w.strip() for w in bold_raw.split(",") if w.strip()]
    italic_words = []
    selected_badge = str(creative.get("badge") or "").strip()
    badge = selected_badge or None

    # Every plan receives a compact editor flow. Free/Gold only see the controls
    # included in their plan; Diamond/MAX additionally get full layout controls.
    if not bypass_layout_editor and not values.get("_layout_editor_done"):
        if not creative.get("creative_layout"):
            creative["creative_layout"] = default_creative_layout(layout)
        if plan in {"diamond", "max"}:
            view = AdCreateLayoutView(interaction.user.id, plan, values, attachments, interaction.guild, interaction.client)
        else:
            view = BasicAdCreateView(interaction.user.id, plan, values, attachments, interaction.guild, interaction.client)
        message_text = view.status_text()
        try:
            preview_card = await view.render_preview()
            message = await interaction.followup.send(message_text, file=discord.File(preview_card, filename="advance-preview.png"), view=view, ephemeral=True, wait=True)
        except Exception as exc:
            print(f"[AdVance] Initial creative preview failed: {type(exc).__name__}: {exc}")
            message = await interaction.followup.send(message_text, view=view, ephemeral=True, wait=True)
        view.message = message
        return

    try:
        campaign_id = await create_campaign(
            user_id=str(interaction.user.id), guild=interaction.guild, badge=badge,
            title=headline, description=ad_text,
            image_url=image_urls[0] if image_urls else None, image_urls=image_urls,
            accent_color=accent, button_color="#635BFF", cta_label=cta, cta_url=(creative.get("cta_url") or "").strip() or None, visit_server_url=(creative.get("visit_server_url") or "").strip() or None, add_friend_url=(creative.get("add_friend_url") or "").strip() or None, ad_layout=layout,
            text_scale=text_scale, bold_words=bold_words, italic_words=italic_words, creative_layout=creative.get("creative_layout"), auto_publish=bool(creative.get("auto_publish")),
            requested_reach=requested, kind="network", payment_status="not_required",
        )
    except ValueError as exc:
        return await interaction.followup.send(f"❌ {exc}", ephemeral=True)

    try:
        result = await start_campaign(bot, campaign_id, interaction.guild)
        from .config import WEB_BASE_URL
        await interaction.followup.send(
            f"✅ **AdVance #{campaign_id} is live.**\nDistributed across **{result['partner_count']}** partner servers for about **{result['target_audience']:,}** audience (requested {requested:,})."
            f"\n\n🔗 Manage images, layout and premium creative controls privately in your AdVance workspace: {WEB_BASE_URL}/#/create",
            ephemeral=True,
        )
    except ValueError as exc:
        await execute("DELETE FROM campaigns WHERE id=? AND status='draft' AND NOT EXISTS (SELECT 1 FROM placements WHERE campaign_id=?)", (campaign_id, campaign_id))
        await interaction.followup.send(f"The ad was not published: {exc}", ephemeral=True)


@app_commands.command(name="advance-botinfo", description="Show what AdVance does and how the plans work")
async def advance_botinfo(interaction):
    embed=discord.Embed(title="AdVance",description="Discord-native advertising infrastructure: ads are distributed to suitable partner servers and managed through the website.",color=discord.Color.blurple())
    embed.add_field(name="How it works",value="Configure the ad channel → create an ad → AdVance distributes the requested reach across suitable partner servers.",inline=False)
    embed.add_field(name="Free · €0/month",value=f"Fair Trades · {_reach_label(FREE_MAX_REACH_MULTIPLIER)} reach · manual push every 3h · max 1 image · standard embed/buttons · 3 pushes/24h · no included Private Ads",inline=False)
    embed.add_field(name=f"Gold · €{GOLD_PRICE_CENTS/100:.2f}/month",value=f"{_reach_label(GOLD_MAX_REACH_MULTIPLIER)} reach · every 2h · 2 images · badge + accent color + bold keywords + 90–120% text size · standard buttons · 10 pushes/24h · 2 Private Ads",inline=False)
    embed.add_field(name=f"Diamond · €{DIAMOND_PRICE_CENTS/100:.2f}/month",value=f"{_reach_label(DIAMOND_MAX_REACH_MULTIPLIER)} reach · every 1.5h · 5 images · all Gold controls + poster editor for positioning/resizing/hide-show and per-element font size · 20 pushes/24h · 5 Private Ads",inline=False)
    embed.add_field(name=f"MAX · €{MAX_PRICE_CENTS/100:.2f}/month",value=f"{_reach_label(MAX_MAX_REACH_MULTIPLIER)} reach · every hour · 5 images · all Diamond controls + full element positioning, per-element font size and visibility, individual button URLs + automatic republish every 3h · 30 pushes/24h · 5 Private Ads",inline=False)
    embed.add_field(name="Website",value=f"[Open AdVance]({WEB_BASE_URL})",inline=False)
    await interaction.response.send_message(embed=embed,ephemeral=True)


@app_commands.command(name="ad-upgrade", description="Open the AdVance plan comparison")
async def ad_upgrade(interaction):
    embed=discord.Embed(title="Upgrade AdVance",description="Choose a plan. Payments are processed securely through the website.",color=discord.Color.gold())
    embed.add_field(name="FREE · €0/month",value="Fair Trades · 2× reach · every 3h · 1 image · standard embed/buttons · 3 pushes/24h · no Private Ad credits",inline=False)
    embed.add_field(name=f"GOLD · €{GOLD_PRICE_CENTS/100:.2f}/month",value=f"{_reach_label(GOLD_MAX_REACH_MULTIPLIER)} reach · every 2h · 2 images · custom badge + embed color + bold keywords + 90–120% text size · standard buttons · 10 pushes/24h · 2 Private Ads",inline=False)
    embed.add_field(name=f"DIAMOND · €{DIAMOND_PRICE_CENTS/100:.2f}/month",value=f"{_reach_label(DIAMOND_MAX_REACH_MULTIPLIER)} reach · every 1.5h · 5 images · all Gold controls + poster editor for positioning/resizing/hide-show and per-element font size · 20 pushes/24h · 5 Private Ads",inline=False)
    embed.add_field(name=f"MAX · €{MAX_PRICE_CENTS/100:.2f}/month",value=f"{_reach_label(MAX_MAX_REACH_MULTIPLIER)} reach · every 1h · 5 images · all Diamond controls + full element positioning, per-element font size and visibility, individual button URLs + automatic republish every 3h · 30 pushes/24h · 5 Private Ads",inline=False)
    view=discord.ui.View()
    view.add_item(discord.ui.Button(label="Open AdVance",style=discord.ButtonStyle.link,url=f"{WEB_BASE_URL}/#/upgrade"))
    await interaction.response.send_message(embed=embed,view=view,ephemeral=True)


@app_commands.command(name="ad-private", description="Open the AdVance website to purchase a Private Ad")
async def ad_private(interaction):
    view=discord.ui.View()
    view.add_item(discord.ui.Button(label="Open Private Ads",style=discord.ButtonStyle.link,url=f"{WEB_BASE_URL}/#/private"))
    await interaction.response.send_message("Private Ads are website-only. Open the AdVance dashboard to choose reach and checkout securely.",view=view,ephemeral=True)




@app_commands.command(name="ad-register", description="Register for the AdVance dashboard with Discord")
async def ad_register(interaction):
    url=f"{WEB_BASE_URL}/?register=1"
    view=discord.ui.View()
    view.add_item(discord.ui.Button(label="Register with Discord", url=url, style=discord.ButtonStyle.link))
    await interaction.response.send_message("Open the secure AdVance registration page. Your Discord email is requested through OAuth; no password is collected. Your ad campaigns will be linked to your Discord account.", view=view, ephemeral=True)


# Compatibility group: preserves the older commands while the new names are rolled out.
ad=app_commands.Group(name="ad",description="AdVance campaign controls")



@ad.command(name="setup",description="Legacy alias for /ad-adchannel")
@app_commands.describe(channel="The server's dedicated advertising channel")
async def ad_setup_legacy(interaction,channel:discord.TextChannel):
    if not await require_manager(interaction): return
    try: await configure_channel(interaction.guild,channel)
    except ValueError as exc: await interaction.response.send_message(str(exc),ephemeral=True); return
    await interaction.response.send_message(f"✅ AdVance is enabled. Ads will be posted in {channel.mention}.",ephemeral=True)

@ad.command(name="help",description="Show the AdVance command guide")
async def ad_help_legacy(interaction):
    await interaction.response.send_message(
        "**AdVance**\n"
        "`/ad-adchannel #channel` → set the ad channel\n"
        "`/ad-adminrole @role` → set the ad creator role\n"
        "`/ad-create` or `/adcreate` → open the ad creation window and editor (Diamond/MAX)\n"
        "`/advance-botinfo` → product info + plans\n"
        "`/ad-upgrade` → Premium plans\n"
        "`/ad-private` → website-only Private Ads\n"
        f"Requirement: **{MIN_MEMBERS}+ members**",ephemeral=True)

@ad.command(name="status",description="Show server AdVance status")
async def ad_status(interaction):
    if not interaction.guild:
        await interaction.response.send_message("Use this command inside a server.",ephemeral=True); return
    row=await execute("SELECT * FROM guilds WHERE id=?",(str(interaction.guild.id),),fetch=True)
    if not row:
        await interaction.response.send_message("Not configured yet. Use `/ad-adchannel #channel`.",ephemeral=True); return
    plan=await get_user_plan(str(interaction.user.id))
    active=await execute("SELECT COUNT(*) AS n FROM campaigns WHERE guild_id=? AND status='active'",(str(interaction.guild.id),),fetch=True)
    await interaction.response.send_message(
        f"**{interaction.guild.name}**\nMembers: **{interaction.guild.member_count or 0}**\nNetwork: **{'Enabled' if row['enabled'] else 'Disabled'}**\nAd channel: **#{row.get('ad_channel_name') or 'not set'}**\nAdmin role: **{row.get('admin_role_name') or 'not set'}**\nYour plan: **{plan.title()}**\nActive ads: **{active['n']}**",ephemeral=True)


@ad.command(name="campaigns",description="List your campaigns")
async def ad_campaigns(interaction):
    if not interaction.guild:
        await interaction.response.send_message("Use this command inside a server.",ephemeral=True); return
    rows=await execute("SELECT id,title,status,requested_reach,kind FROM campaigns WHERE guild_id=? ORDER BY id DESC LIMIT 10",(str(interaction.guild.id),),fetchall=True)
    if not rows:
        await interaction.response.send_message("No campaigns yet. Use `/ad-create`.",ephemeral=True); return
    lines=[f"`#{r['id']}` **{r['title']}** · {r['kind']} · {r['status']} · reach {r['requested_reach']:,}" for r in rows]
    await interaction.response.send_message("\n".join(lines),ephemeral=True)


@ad.command(name="start",description="Start an existing campaign")
@app_commands.describe(campaign_id="Campaign ID")
async def ad_start(interaction,campaign_id:int):
    if not require_guild(interaction):
        await interaction.response.send_message("Use this command inside a server.",ephemeral=True); return
    await interaction.response.defer(ephemeral=True)
    try:
        result=await start_campaign(bot,campaign_id,interaction.guild)
        await interaction.followup.send(f"✅ Campaign **#{campaign_id}** is live across **{result['partner_count']}** servers for about **{result['target_audience']:,}** audience.",ephemeral=True)
    except ValueError as exc:
        await interaction.followup.send(str(exc),ephemeral=True)


@ad.command(name="stats",description="Show campaign stats")
@app_commands.describe(campaign_id="Campaign ID")
async def ad_stats(interaction,campaign_id:int):
    if not interaction.guild:
        await interaction.response.send_message("Use this command inside a server.",ephemeral=True); return
    c=await execute("SELECT * FROM campaigns WHERE id=? AND guild_id=?",(campaign_id,str(interaction.guild.id)),fetch=True)
    if not c:
        await interaction.response.send_message("Campaign not found.",ephemeral=True); return
    p=await execute("SELECT * FROM placements WHERE campaign_id=?",(campaign_id,),fetchall=True)
    await interaction.response.send_message(
        f"**{c['title']}** · {c['status']}\nRequested reach: **{c['requested_reach']:,}**\nPlacements: **{len(p)}**\nDelivered audience: **{sum(x['target_audience'] for x in p):,}**\nClicks: **{sum(x['clicks'] for x in p)}**",ephemeral=True)


@ad.command(name="stop",description="Stop a campaign and remove live placements")
@app_commands.describe(campaign_id="Campaign ID")
async def ad_stop(interaction,campaign_id:int):
    if not require_guild(interaction):
        await interaction.response.send_message("Use this command inside a server.",ephemeral=True); return
    ok=await stop_campaign(bot,campaign_id,str(interaction.guild.id))
    await interaction.response.send_message("✅ Campaign stopped and live placements removed." if ok else "No active campaign found.",ephemeral=True)



# New command surface: /ad-edit start|stop|edit [which]
ad_edit=app_commands.Group(name="ad-edit", description="Start, stop or edit an existing AdVance campaign")

async def campaign_autocomplete(interaction: discord.Interaction, current: str):
    if not interaction.guild: return []
    rows=await execute("SELECT id,title,status FROM campaigns WHERE guild_id=? ORDER BY id DESC LIMIT 25",(str(interaction.guild.id),),fetchall=True)
    current=current.lower().strip()
    return [app_commands.Choice(name=f"#{r['id']} · {r['title'][:80]} · {r['status']}", value=str(r['id'])) for r in rows if not current or current in str(r['id']) or current in r['title'].lower()][:25]

@ad_edit.command(name="start", description="Start an existing campaign")
@app_commands.describe(which="Choose the campaign")
async def ad_edit_start(interaction, which: str):
    if not require_guild(interaction): return await interaction.response.send_message("Use this command inside a server.",ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        result=await start_campaign(bot,int(which),interaction.guild)
        await interaction.followup.send(f"✅ Campaign **#{which}** is live across **{result['partner_count']}** partner servers.",ephemeral=True)
    except (ValueError, TypeError) as exc: await interaction.followup.send(f"❌ {exc}",ephemeral=True)
ad_edit_start.autocomplete("which")(campaign_autocomplete)

@ad_edit.command(name="stop", description="Stop an active campaign")
@app_commands.describe(which="Choose the campaign")
async def ad_edit_stop(interaction, which: str):
    if not require_guild(interaction): return await interaction.response.send_message("Use this command inside a server.",ephemeral=True)
    ok=await stop_campaign(bot,int(which),str(interaction.guild.id))
    await interaction.response.send_message("✅ Campaign stopped and live placements removed." if ok else "❌ Active campaign not found.",ephemeral=True)
ad_edit_stop.autocomplete("which")(campaign_autocomplete)

@ad_edit.command(name="edit", description="Edit an existing campaign")
@app_commands.describe(which="Choose the campaign")
async def ad_edit_edit(interaction, which: str):
    if not require_guild(interaction): return await interaction.response.send_message("Use this command inside a server.",ephemeral=True)
    row=await execute("SELECT * FROM campaigns WHERE id=? AND guild_id=?",(int(which),str(interaction.guild.id)),fetch=True)
    if not row: return await interaction.response.send_message("❌ Campaign not found.",ephemeral=True)
    await interaction.response.send_modal(EditAdModal(row))
ad_edit_edit.autocomplete("which")(campaign_autocomplete)

class EditAdModal(discord.ui.Modal, title="Edit AdVance campaign"):
    def __init__(self, campaign):
        super().__init__(); self.campaign_id=campaign["id"]
        self.headline.default=campaign["title"]; self.text.default=campaign["description"]; self.reach.default=str(campaign["requested_reach"])
    headline=discord.ui.TextInput(label="Headline", max_length=80)
    text=discord.ui.TextInput(label="Ad text", style=discord.TextStyle.paragraph, max_length=1000)
    reach=discord.ui.TextInput(label="Requested reach", max_length=8)
    async def on_submit(self, interaction):
        if not require_guild(interaction): return await interaction.response.send_message("Use this command inside a server.",ephemeral=True)
        row=await execute("SELECT * FROM campaigns WHERE id=? AND guild_id=?",(self.campaign_id,str(interaction.guild.id)),fetch=True)
        if not row: return await interaction.response.send_message("❌ Campaign not found.",ephemeral=True)
        try: reach=int(str(self.reach.value).replace(",",""))
        except ValueError: return await interaction.response.send_message("❌ Reach must be a whole number.",ephemeral=True)
        plan=await get_user_plan(str(interaction.user.id)); max_reach=(interaction.guild.member_count or 0)*({"free":2,"gold":2.5,"diamond":3,"max":3.5}[plan])
        if reach<1 or reach>max_reach: return await interaction.response.send_message(f"❌ Your {plan.title()} plan allows up to {max_reach:,} reach here.",ephemeral=True)
        if row["status"] == "active":
            await stop_campaign(bot, self.campaign_id, str(interaction.guild.id))
        await execute("UPDATE campaigns SET title=?,description=?,requested_reach=?,status='stopped',stopped_at=? WHERE id=?",(str(self.headline.value).strip(),str(self.text.value).strip(),reach,now_iso(),self.campaign_id))
        await interaction.response.send_message(f"✅ Campaign **#{self.campaign_id}** updated. Start it again with `/ad-edit start`.",ephemeral=True)


async def handle_relay_create_modal(interaction, source_payload, values):
    if not require_guild(interaction):
        return await interaction.followup.send("Use this command inside a server.", ephemeral=True)
    row = await execute("SELECT * FROM guilds WHERE id=?", (str(interaction.guild.id),), fetch=True)
    if not row or not row["enabled"] or not row["ad_channel_id"]:
        return await interaction.followup.send("❌ Run `/set-up` first and choose an ad channel + admin role.", ephemeral=True)
    if not is_ad_admin(interaction.user, row.get("admin_role_id")):
        return await interaction.followup.send("❌ You are not allowed to create ads. Use the configured AdVance admin role or administrator permissions.", ephemeral=True)
    if not is_eligible_guild(interaction.guild):
        return await interaction.followup.send(f"❌ Your server needs at least {MIN_MEMBERS} members.", ephemeral=True)
    channel = interaction.guild.get_channel(int(row["ad_channel_id"])) if row.get("ad_channel_id") else None
    readiness_error = format_channel_readiness_error(interaction.guild, channel)
    if readiness_error:
        return await interaction.followup.send(readiness_error, ephemeral=True)

    plan = await get_user_plan(str(interaction.user.id))
    source_data = ((source_payload or {}).get("data") or {})
    resolved = source_data.get("resolved") or {}
    option_values = ((source_payload or {}).get("data") or {}).get("options") or []
    attachment_urls = []
    attachment_types = []
    wanted = {"image1", "image2", "image3", "image4", "image5"}
    attachment_ids = []
    for opt in option_values:
        if opt.get("name") in wanted and opt.get("value") is not None:
            attachment_ids.append(str(opt["value"]))
    attachments = resolved.get("attachments") or {}
    for aid in attachment_ids:
        a = attachments.get(aid) or {}
        url = a.get("url")
        if url:
            attachment_urls.append(url)
            attachment_types.append((a.get("content_type") or "").lower())
    max_images = {"free": 1, "gold": 2, "diamond": 5, "max": 5}.get(plan, 1)
    if len(attachment_urls) > max_images:
        return await interaction.followup.send(f"🔒 Your {plan.title()} plan allows a maximum of {max_images} images per ad.", ephemeral=True)
    if any(t and not t.startswith("image/") for t in attachment_types):
        return await interaction.followup.send("❌ Only image attachments are allowed.", ephemeral=True)

    try:
        requested = int(str(values.get("reach", "")).strip().replace(",", ""))
    except ValueError:
        return await interaction.followup.send("❌ Requested reach must be a whole number.", ephemeral=True)

    # These values came from the original /ad-create command-bar options held by
    # the relay. Only Headline, Text and Reach are inside the native modal.
    option_map = {str(opt.get("name")): opt.get("value") for opt in option_values if isinstance(opt, dict)}
    badge_v = str(option_map.get("badge") or "").strip() or None
    accent = str(option_map.get("accent_color") or "").strip() or "#635BFF"
    cta = str(option_map.get("cta_label") or "").strip() or "Join Server"
    layout = "classic"
    try:
        text_scale = float(option_map.get("text_scale") or 1.0)
    except (TypeError, ValueError):
        return await interaction.followup.send("❌ Text size must be a number between 0.9 and 1.2.", ephemeral=True)
    bold_raw = str(option_map.get("bold_words") or "")
    bold_words = [w.strip() for w in bold_raw.split(",") if w.strip()]
    italic_words = []
    try:
        campaign_id = await create_campaign(
            user_id=str(interaction.user.id), guild=interaction.guild, badge=badge_v,
            title=str(values.get("headline", "")).strip(),
            description=str(values.get("text", "")).strip(),
            image_url=(attachment_urls[0] if attachment_urls else None),
            image_urls=attachment_urls, accent_color=accent, button_color="#635BFF", cta_label=cta, cta_url=(option_map.get("cta_url") or "").strip() or None, visit_server_url=(option_map.get("visit_server_url") or "").strip() or None, add_friend_url=(option_map.get("add_friend_url") or "").strip() or None, ad_layout=layout,
            text_scale=text_scale, bold_words=bold_words, italic_words=italic_words, auto_publish=bool(option_map.get("auto_publish")), requested_reach=requested, kind="network", payment_status="not_required",
        )
    except ValueError as exc:
        return await interaction.followup.send(f"❌ {exc}", ephemeral=True)

    try:
        result = await start_campaign(bot, campaign_id, interaction.guild)
        await interaction.followup.send(
            f"✅ **AdVance #{campaign_id} is live.**\nDistributed across **{result['partner_count']}** partner servers for about **{result['target_audience']:,}** available audience (requested {requested:,}).",
            ephemeral=True,
        )
    except ValueError as exc:
        await interaction.followup.send(f"Campaign **#{campaign_id}** was created, but could not go live yet: {exc}", ephemeral=True)


async def handle_relay_edit_modal(interaction, campaign_id, values):
    if not require_guild(interaction):
        return await interaction.followup.send("Use this command inside a server.", ephemeral=True)
    try:
        cid = int(campaign_id)
    except (TypeError, ValueError):
        return await interaction.followup.send("❌ Invalid campaign.", ephemeral=True)
    row = await execute("SELECT * FROM campaigns WHERE id=? AND guild_id=?", (cid, str(interaction.guild.id)), fetch=True)
    if not row:
        return await interaction.followup.send("❌ Campaign not found.", ephemeral=True)
    try:
        reach = int(str(values.get("reach", "")).strip().replace(",", ""))
    except ValueError:
        return await interaction.followup.send("❌ Reach must be a whole number.", ephemeral=True)
    plan = await get_user_plan(str(interaction.user.id))
    max_reach = (interaction.guild.member_count or 0) * ({"free": 2, "gold": 2, "diamond": 3}[plan])
    if reach < 1 or reach > max_reach:
        return await interaction.followup.send(f"❌ Your {plan.title()} plan allows up to {max_reach:,} reach here.", ephemeral=True)
    if row["status"] == "active":
        await stop_campaign(bot, cid, str(interaction.guild.id))
    await execute(
        "UPDATE campaigns SET title=?,description=?,requested_reach=?,status='stopped',stopped_at=? WHERE id=?",
        (str(values.get("headline", "")).strip(), str(values.get("text", "")).strip(), reach, now_iso(), cid),
    )
    await interaction.followup.send(f"✅ Campaign **#{cid}** updated. Start it again with `/ad-edit start`.", ephemeral=True)

# /ad-vance info|commands
ad_vance=app_commands.Group(name="ad-vance", description="AdVance information and commands")
@ad_vance.command(name="info", description="Explain AdVance")
async def ad_vance_info(interaction):
    await interaction.response.send_message(f"**AdVance** connects Discord communities into a controlled ad network. A campaign is checked for server eligibility, channel visibility, bot permissions and available partner reach before it goes live.\n\n**Minimum:** {MIN_MEMBERS} members\n**Free:** 2× reach, 1 image, 3h cooldown\n**Gold (€2.99):** 2.5× reach, 2 images, 2h cooldown, 2 Private Ads\n**Diamond (€5.99):** 3× reach, 5 images, 90m cooldown, the poster editor (move/resize/hide elements and set each element’s font size), 5 Private Ads\n**MAX (€7.99):** 3.5× reach, 5 images, 1h cooldown, the poster editor plus individual button target URLs and automatic 3h republish, 5 Private Ads\n\nWebsite: {WEB_BASE_URL}",ephemeral=True)
@ad_vance.command(name="commands", description="Show all AdVance commands")
async def ad_vance_commands(interaction):
    await interaction.response.send_message("**AdVance commands**\n`/set-up` — configure ad channel + admin role\n`/ad-create` or `/adcreate` — create an ad and open the creative editor (Diamond/MAX)\n`/ad-edit start|stop|edit` — control existing ads\n`/ad-push` — manual republish with plan cooldown\n`/autopublish` — MAX-only automatic republish every 3 hours\n`/ad-dashboard` — compact Discord dashboard\n`/ad-vance info|commands` — product/help\n`/ad-upgrade` — subscriptions\n`/ad-private` — Private Ads website\n`/advance-botinfo` — plans and product info",ephemeral=True)

@app_commands.command(name="ad-dashboard", description="Open a live AdVance dashboard inside Discord")
async def ad_dashboard(interaction):
    if not interaction.guild: return await interaction.response.send_message("Use this command inside a server.",ephemeral=True)
    gid=str(interaction.guild.id); row=await execute("SELECT * FROM guilds WHERE id=?",(gid,),fetch=True)
    campaigns=await execute("SELECT id,title,status,requested_reach FROM campaigns WHERE guild_id=? ORDER BY id DESC LIMIT 5",(gid,),fetchall=True)
    active=sum(1 for c in campaigns if c["status"]=="active")
    plan=await get_user_plan(str(interaction.user.id))
    embed=discord.Embed(title="AdVance Dashboard",description=f"**{interaction.guild.name}** · live server data",color=discord.Color.blurple())
    embed.add_field(name="Setup",value=f"Ad channel: {'#'+row['ad_channel_name'] if row and row.get('ad_channel_name') else 'Not configured'}\nAdmin role: {('@'+row['admin_role_name']) if row and row.get('admin_role_name') else 'Not configured'}\nMembers: {(interaction.guild.member_count or 0):,}",inline=True)
    embed.add_field(name="Account",value=f"Plan: **{plan.title()}**\nActive campaigns: **{active}**",inline=True)
    embed.add_field(name="Recent ads",value="\n".join(f"`#{c['id']}` {c['title'][:50]} · **{c['status']}** · {c['requested_reach']:,}" for c in campaigns) or "No campaigns yet.",inline=False)
    view=discord.ui.View(timeout=120)
    view.add_item(discord.ui.Button(label="Create Ad",style=discord.ButtonStyle.link,url=f"{WEB_BASE_URL}/#/create"))
    view.add_item(discord.ui.Button(label="Website",style=discord.ButtonStyle.link,url=WEB_BASE_URL))
    await interaction.response.send_message(embed=embed,view=view,ephemeral=True)

@app_commands.command(name="autopublish", description="Enable or disable automatic 3-hour republishing for MAX ads")
@app_commands.describe(campaign_id="Your active campaign ID", enabled="Turn automatic publishing on or off")
async def autopublish(interaction: discord.Interaction, campaign_id: int, enabled: bool = True):
    if not interaction.guild:
        return await interaction.response.send_message("Use this command inside the source server.", ephemeral=True)
    plan = await get_user_plan(str(interaction.user.id))
    if plan != "max":
        return await interaction.response.send_message("🔒 `/autopublish` is exclusive to the MAX plan. Upgrade on the AdVance website.", ephemeral=True)
    row = await execute("SELECT id,status,plan,creator_user_id FROM campaigns WHERE id=? AND guild_id=?", (campaign_id, str(interaction.guild.id)), fetch=True)
    if not row or row.get("status") != "active":
        return await interaction.response.send_message("Choose one of your active campaign IDs. Create and launch it with `/ad-create` first.", ephemeral=True)
    if row.get("plan") != "max" or str(row.get("creator_user_id")) != str(interaction.user.id):
        return await interaction.response.send_message("Only the creator's active MAX campaign can use automatic publishing.", ephemeral=True)
    await execute("UPDATE campaigns SET auto_publish=?,last_auto_publish_at=? WHERE id=?", (1 if enabled else 0, now_iso() if enabled else None, campaign_id))
    if not enabled:
        await release_autopublish_assets_to_discord(bot, campaign_id)
    state = "enabled — AdVance will republish this campaign about every 3 hours" if enabled else "disabled; retained source images were released"
    await interaction.response.send_message(f"✅ Auto-publish {state} for campaign **#{campaign_id}**.", ephemeral=True)

@app_commands.command(name="ad-push", description="Manually republish an active campaign using your plan cooldown")
@app_commands.describe(campaign_id="Active campaign ID")
async def ad_push(interaction: discord.Interaction, campaign_id: int):
    if not interaction.guild:
        return await interaction.response.send_message("Use this command inside the source server.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    row = await execute("SELECT * FROM campaigns WHERE id=? AND guild_id=?", (campaign_id, str(interaction.guild.id)), fetch=True)
    if not row or row.get("status") != "active" or str(row.get("creator_user_id")) != str(interaction.user.id):
        return await interaction.followup.send("Choose one of your own active campaigns.", ephemeral=True)
    try:
        result = await republish_campaign(bot, campaign_id, interaction.guild, automatic=False)
        await interaction.followup.send(f"✅ Campaign **#{campaign_id}** pushed to {result['partner_count']} partner servers (about {result['target_audience']:,} audience).", ephemeral=True)
    except ValueError as exc:
        await interaction.followup.send(f"❌ {exc}", ephemeral=True)


bot.tree.add_command(autopublish)
bot.tree.add_command(ad_push)
bot.tree.add_command(set_up)
bot.tree.add_command(ad_adchannel)
bot.tree.add_command(ad_adminrole)
bot.tree.add_command(ad_create)
bot.tree.add_command(adcreate)
bot.tree.add_command(advance_botinfo)
bot.tree.add_command(ad_upgrade)
bot.tree.add_command(ad_private)
bot.tree.add_command(ad)
bot.tree.add_command(ad_edit)
bot.tree.add_command(ad_vance)
bot.tree.add_command(ad_dashboard)


@bot.tree.error
async def command_error(interaction,error):
    print(f"[AdVance] Command error: {error!r}")
    message="Something went wrong. Please try again."
    if isinstance(error,app_commands.MissingPermissions): message="You do not have the required Discord permissions."
    try:
        if interaction.response.is_done(): await interaction.followup.send(message,ephemeral=True)
        else: await interaction.response.send_message(message,ephemeral=True)
    except Exception: pass


async def run_bot():
    """Keep the Discord worker alive and retry if the runtime injects env late."""
    import os
    from discord.errors import LoginFailure
    while not bot.is_closed():
        token = get_discord_token()
        if not token:
            env_keys = sorted(k for k in os.environ.keys() if k.strip().upper() in {"DISCORD_BOT_TOKEN", "DISCORD_TOKEN", "BOT_TOKEN", "TOKEN"})
            print("[AdVance] Discord bot token NOT FOUND in the process environment.")
            print(f"[AdVance] Matching token keys visible to Python: {env_keys or '[none]'}")
            print("[AdVance] Retrying token lookup in 20 seconds; no secret is printed.")
            await asyncio.sleep(20)
            continue
        print("[AdVance] Discord bot token detected. Starting Discord connection...")
        try:
            await bot.start(token)
        except LoginFailure:
            print("[AdVance] Discord rejected the configured bot token. Check that Render uses the token from the same Discord Application as DISCORD_CLIENT_ID. No retry loop will run with a rejected token.")
            try:
                await bot.close()
            except Exception:
                pass
            return
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            details = str(exc).casefold()
            status = getattr(exc, "status", None)
            is_cloudflare_1015 = status == 429 and (
                "error 1015" in details
                or "used cloudflare to restrict access" in details
                or ("access denied" in details and "cloudflare" in details)
            )
            if is_cloudflare_1015:
                print("[AdVance] Discord returned Cloudflare Error 1015 (HTTP 429): this is a temporary egress-IP rate block, not proof of an invalid bot token.")
                print("[AdVance] Stopping automatic login retries to avoid extending the block. Let the cooldown pass before restarting; if it persists, move the bot worker to a different outbound IP/host.")
                try:
                    await bot.close()  # also closes discord.py's aiohttp session
                except Exception as close_exc:
                    print(f"[AdVance] Cleanup warning after Cloudflare block: {close_exc}")
                return
            print(f"[AdVance] Discord connection stopped: {type(exc).__name__}: {exc}")
            await asyncio.sleep(60)
        else:
            # bot.start can return after a clean close; do not spin.
            if bot.is_closed():
                break
            await asyncio.sleep(5)

