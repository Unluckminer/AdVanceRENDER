import asyncio, logging, re
import discord
from discord import app_commands
from . import database as db
from .config import MIN_MEMBERS, PLANS, FRONTEND_URL
from .api.media import store_media, cleanup as cleanup_media
from .services import ads as ads_svc

log = logging.getLogger("advance.bot")
COLORS = {"blurple": discord.ButtonStyle.blurple, "green": discord.ButtonStyle.green, "red": discord.ButtonStyle.red, "grey": discord.ButtonStyle.grey}
BADGES = ["Gaming", "Community", "Roleplay", "Anime", "Art", "Music", "Tech", "Other"]
SIZE_PREFIX = {"large": "# ", "normal": "## ", "small": "### "}

class AdBot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self.ready_event = asyncio.Event()
    async def setup_hook(self):
        await self.tree.sync()
bot = AdBot()
tree = bot.tree

# ---------- Server-Pruefung ----------
async def refresh_guild(guild: discord.Guild):
    row = await db.pool.fetchrow("SELECT ad_channel_id, admin_role_id FROM guilds WHERE guild_id=$1", guild.id)
    ch_id, role_id = (row["ad_channel_id"], row["admin_role_id"]) if row else (None, None)
    problems = []
    if (guild.member_count or 0) < MIN_MEMBERS: problems.append(f"Mindestens {MIN_MEMBERS} Mitglieder noetig.")
    ch = guild.get_channel(ch_id) if ch_id else None
    if not ch: problems.append("Kein Werbekanal gesetzt (/ad-adchannel).")
    else:
        p = ch.permissions_for(guild.me)
        miss = [n for n in ("view_channel", "send_messages", "embed_links") if not getattr(p, n)]
        if miss: problems.append("Bot-Rechte im Werbekanal fehlen: " + ", ".join(miss))
    if not role_id or not guild.get_role(role_id): problems.append("Keine gueltige Admin-Rolle (/ad-adminrole).")
    await db.pool.execute("""INSERT INTO guilds(guild_id,name,member_count,bot_present,enabled,problems,last_scan) VALUES($1,$2,$3,true,$4,$5,now())
        ON CONFLICT (guild_id) DO UPDATE SET name=$2, member_count=$3, bot_present=true, enabled=$4, problems=$5, last_scan=now()""",
        guild.id, guild.name, guild.member_count or 0, not problems, problems)
    return problems

@bot.event
async def on_ready():
    for g in bot.guilds:
        try: await refresh_guild(g)
        except Exception: log.exception("refresh failed %s", g.id)
    bot.ready_event.set(); log.info("Bot online als %s (%d Server)", bot.user, len(bot.guilds))

@bot.event
async def on_guild_join(guild): await refresh_guild(guild)

@bot.event
async def on_guild_remove(guild):
    await db.pool.execute("UPDATE guilds SET bot_present=false, enabled=false WHERE guild_id=$1", guild.id)

async def is_guild_admin(i: discord.Interaction) -> bool:
    p = i.user.guild_permissions
    if p.administrator or p.manage_guild: return True
    rid = await db.pool.fetchval("SELECT admin_role_id FROM guilds WHERE guild_id=$1", i.guild_id)
    return bool(rid and any(r.id == rid for r in i.user.roles))

async def deny(i): await i.response.send_message("Dafuer brauchst du Manage-Server oder die AdVance-Admin-Rolle.", ephemeral=True)

# ---------- Anzeige als Discord-Nachricht ----------
def _style(text, mode):
    if mode == "bold": return "\n".join(f"**{l}**" if l.strip() else l for l in text.split("\n"))
    if mode == "quote": return "\n".join("> " + l for l in text.split("\n"))
    return text

def build_message(ad, ad_id):
    lay = ad["layout"] or {}
    head = SIZE_PREFIX.get(ad["text_size"], "## ") + ad["headline"]
    desc = _style(ad["description"], lay.get("desc_style")) if ad["description"] else ""
    bold_words = [w.strip() for w in str(lay.get("bold_words") or "").split(",") if w.strip()]
    for word in bold_words[:20]:
        desc = re.sub(rf"(?i)(?<!\w)({re.escape(word)})(?!\w)", r"**\1**", desc)
    parts = [desc, head] if lay.get("headline_position") == "bottom" else [head, desc]
    url = FRONTEND_URL or "https://discord.com"
    accent = str(lay.get("accent_color") or "#5865F2")
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", accent): accent = "#5865F2"
    e = discord.Embed(url=url, color=int(accent[1:], 16), description="\n\n".join(x for x in parts if x))
    if ad["badge"]: e.set_author(name=ad["badge"])
    e.set_footer(text="Anzeige - AdVance Netzwerk")
    imgs = ad["images"] or []
    embeds = [e]
    if imgs:
        e.set_image(url=imgs[0])
        for u in imgs[1:5]: embeds.append(discord.Embed(url=url, color=0x2B2D31).set_image(url=u))
    v = discord.ui.View(timeout=None)
    if ad["button_label"] and ad["button_url"]:
        v.add_item(discord.ui.Button(label=ad["button_label"], style=COLORS.get(str(ad.get("button_color") or "blurple"), discord.ButtonStyle.blurple), custom_id=f"adv_click:{ad_id}"))
    v.add_item(discord.ui.Button(label="Report", style=discord.ButtonStyle.secondary, custom_id=f"adv_report:{ad_id}"))
    return embeds, v

async def handle_click(i: discord.Interaction, ad_id: int):
    ad = await db.pool.fetchrow("SELECT button_label, button_url FROM ads WHERE id=$1 AND status='active'", ad_id)
    if not ad or not ad["button_url"]:
        return await i.response.send_message("Diese Anzeige ist nicht mehr verfuegbar.", ephemeral=True)
    await db.pool.execute("INSERT INTO ad_clicks(ad_id,clicker_id,guild_id) VALUES($1,$2,$3)", ad_id, i.user.id, i.guild_id)
    v = discord.ui.View(); v.add_item(discord.ui.Button(label=ad["button_label"], url=ad["button_url"]))
    await i.response.send_message("Weiter zur Seite des Werbenden:", view=v, ephemeral=True)

class ReportModal(discord.ui.Modal, title="Anzeige melden"):
    reason = discord.ui.TextInput(label="Grund", max_length=100)
    details = discord.ui.TextInput(label="Details (optional)", style=discord.TextStyle.paragraph, required=False, max_length=500)
    def __init__(self, ad_id): super().__init__(); self.ad_id = ad_id
    async def on_submit(self, i: discord.Interaction):
        origin = await db.pool.fetchval("SELECT guild_id FROM ads WHERE id=$1", self.ad_id)
        await db.pool.execute("""INSERT INTO reports(ad_id,reporter_discord_id,origin_guild_id,target_guild_id,channel_id,reason,details) VALUES($1,$2,$3,$4,$5,$6,$7)""",
                              self.ad_id, i.user.id, origin, i.guild_id, i.channel_id, str(self.reason), str(self.details) or None)
        await i.response.send_message("Danke, die Meldung wurde an das AdVance-Team gesendet.", ephemeral=True)

@bot.event
async def on_interaction(i: discord.Interaction):
    # Only handle AdVance's own persistent ad buttons. Leave slash commands,
    # modal submissions, and CreativeView components to discord.py's command tree/views.
    if i.type != discord.InteractionType.component:
        return
    cid = (i.data or {}).get("custom_id", "")
    m = re.fullmatch(r"adv_report:(\d+)", cid)
    if m:
        return await i.response.send_modal(ReportModal(int(m.group(1))))
    m = re.fullmatch(r"adv_click:(\d+)", cid)
    if m:
        return await handle_click(i, int(m.group(1)))

# ---------- Slash-Commands ----------
@tree.command(name="ad-adchannel", description="Set the channel where network ads are posted")
@app_commands.guild_only()
async def ad_adchannel(i: discord.Interaction, channel: discord.TextChannel):
    if not await is_guild_admin(i): return await deny(i)
    p = channel.permissions_for(i.guild.me)
    miss = [n for n in ("view_channel", "send_messages", "embed_links") if not getattr(p, n)]
    if miss: return await i.response.send_message("Mir fehlen Rechte in " + channel.mention + ": " + ", ".join(miss), ephemeral=True)
    await db.pool.execute("""INSERT INTO guilds(guild_id,name,member_count,ad_channel_id) VALUES($1,$2,$3,$4)
        ON CONFLICT (guild_id) DO UPDATE SET ad_channel_id=$4""", i.guild_id, i.guild.name, i.guild.member_count or 0, channel.id)
    pr = await refresh_guild(i.guild)
    await i.response.send_message(f"Werbekanal: {channel.mention}." + ("\nNoch offen:\n- " + "\n- ".join(pr) if pr else "\nDein Server ist jetzt Teil des Netzwerks."), ephemeral=True)

@tree.command(name="ad-adminrole", description="Set the AdVance admin role")
@app_commands.guild_only()
async def ad_adminrole(i: discord.Interaction, role: discord.Role):
    if not await is_guild_admin(i): return await deny(i)
    await db.pool.execute("""INSERT INTO guilds(guild_id,name,member_count,admin_role_id) VALUES($1,$2,$3,$4)
        ON CONFLICT (guild_id) DO UPDATE SET admin_role_id=$4""", i.guild_id, i.guild.name, i.guild.member_count or 0, role.id)
    pr = await refresh_guild(i.guild)
    await i.response.send_message(f"Admin-Rolle: {role.mention}." + ("\nNoch offen:\n- " + "\n- ".join(pr) if pr else "\nDein Server ist jetzt Teil des Netzwerks."), ephemeral=True)

@tree.command(name="ad-register", description="Link your Discord account with AdVance")
async def ad_register(i: discord.Interaction):
    u = await db.pool.fetchrow("SELECT plan FROM users WHERE discord_id=$1", i.user.id)
    msg = f"Dein Konto ist verknuepft (Plan: {PLANS[u['plan']]['name']})." if u else f"Melde dich einmal an, um dein Konto zu verknuepfen: {FRONTEND_URL}"
    await i.response.send_message(msg, ephemeral=True)

class AdModal(discord.ui.Modal, title="Create your AdVance ad"):
    headline = discord.ui.TextInput(label="Headline", max_length=80, placeholder="A clear, memorable headline")
    description = discord.ui.TextInput(label="Ad text", style=discord.TextStyle.paragraph, required=False, max_length=500, placeholder="Tell people why they should join")
    button_label = discord.ui.TextInput(label="Button label (optional)", required=False, max_length=32, placeholder="Join server")
    button_url = discord.ui.TextInput(label="Button URL (optional)", required=False, max_length=300, placeholder="https://discord.gg/…")
    requested_reach = discord.ui.TextInput(label="Target reach", max_length=10, required=True, placeholder="Enter a number")

    def __init__(self, owner_id: int, plan: str, attachments, max_reach: int):
        super().__init__(timeout=600)
        self.owner_id = owner_id
        self.plan = plan
        self.attachments = attachments
        self.max_reach = max_reach
        self.requested_reach.default = str(max_reach)

    async def on_submit(self, i: discord.Interaction):
        if i.user.id != self.owner_id:
            return await i.response.send_message("This creator belongs to the user who opened it.", ephemeral=True)
        label, url = str(self.button_label.value or "").strip(), str(self.button_url.value or "").strip()
        if bool(label) != bool(url):
            return await i.response.send_message("A button needs both a label and an https:// URL.", ephemeral=True)
        if url and not url.startswith("https://"):
            return await i.response.send_message("Button links must start with https://.", ephemeral=True)
        try:
            requested_reach = int(str(self.requested_reach.value).replace(",", "").strip())
        except (TypeError, ValueError):
            return await i.response.send_message("Target reach must be a whole number.", ephemeral=True)
        if requested_reach < 1 or requested_reach > self.max_reach:
            return await i.response.send_message(f"Target reach must be between 1 and {self.max_reach:,} for your server and plan.".replace(",", "."), ephemeral=True)
        if not i.guild or not i.guild_id:
            return await i.response.send_message("Run the ad creator inside your configured Discord server.", ephemeral=True)
        current = await db.pool.fetchrow("SELECT plan,banned FROM users WHERE discord_id=$1", self.owner_id)
        if not current or current["banned"]:
            return await i.response.send_message("Your AdVance account is unavailable. Sign in again and retry.", ephemeral=True)
        if current["plan"] != self.plan:
            return await i.response.send_message("Your plan changed while the editor was open. Please run /adcreate again.", ephemeral=True)
        origin = await db.pool.fetchrow("SELECT member_count,enabled,banned FROM guilds WHERE guild_id=$1", i.guild_id)
        if not origin or not origin["enabled"] or origin["banned"]:
            return await i.response.send_message("This server is no longer eligible. Check /set-up and try again.", ephemeral=True)
        fresh_cap = max(1, int((origin["member_count"] or 0) * PLANS[self.plan]["reach_mult"]))
        if requested_reach > fresh_cap:
            return await i.response.send_message(f"The current plan limit for this server is {fresh_cap:,} members.".replace(",", "."), ephemeral=True)
        remaining = await ads_svc.cooldown_remaining(self.owner_id, self.plan)
        if remaining > 0:
            return await i.response.send_message(f"Your network upload cooldown is still active for about {max(1, (remaining + 59) // 60)} more minute(s).", ephemeral=True)
        if len(self.attachments) > PLANS[self.plan]["max_images"]:
            return await i.response.send_message(f"Your plan allows up to {PLANS[self.plan]['max_images']} image(s) per ad.", ephemeral=True)
        await i.response.defer(ephemeral=True, thinking=True)
        image_urls = []
        try:
            for attachment in self.attachments:
                if not str(attachment.content_type or "").lower().startswith("image/"):
                    raise ValueError("Only image attachments are allowed.")
                if attachment.size > 5 * 1024 * 1024:
                    raise ValueError("Each image must be 5 MB or smaller.")
                image_urls.append(await store_media(self.owner_id, await attachment.read()))
            view = CreativeView(
                owner_id=self.owner_id, plan=self.plan, guild_id=i.guild_id,
                headline=str(self.headline.value).strip(),
                description=str(self.description.value or "").strip(),
                badge=None,
                images=image_urls, button_label=label or None, button_url=url or None,
                requested_reach=requested_reach,
                button_color="blurple",
            )
            message = await i.followup.send(
                content="**Your ad is ready for review.** Adjust the creative settings below, check the preview, then save it or publish it.",
                embeds=view.preview_embeds(), view=view, ephemeral=True, wait=True,
            )
            view.message = message
        except ValueError as exc:
            if image_urls: await cleanup_media(self.owner_id, image_urls)
            await i.followup.send(f"Could not prepare your ad: {exc}", ephemeral=True)
        except Exception:
            if image_urls: await cleanup_media(self.owner_id, image_urls)
            log.exception("Discord ad creation failed for %s", self.owner_id)
            await i.followup.send("The ad could not be prepared. Please try again or create it in the dashboard.", ephemeral=True)


class BrandSettingsModal(discord.ui.Modal, title="Creative Studio · Brand settings"):
    accent = discord.ui.TextInput(label="Accent colour (HEX)", default="#5865F2", max_length=7, required=True)
    bold_words = discord.ui.TextInput(label="Bold keywords (comma separated)", required=False, max_length=200, placeholder="event, giveaway, community")

    def __init__(self, view):
        super().__init__(timeout=300)
        self.parent_view = view
        self.accent.default = str(view.layout.get("accent_color") or "#5865F2")[:7]
        self.bold_words.default = str(view.layout.get("bold_words") or "")[:200]

    async def on_submit(self, i: discord.Interaction):
        view = self.parent_view
        if i.user.id != view.owner_id:
            return await i.response.send_message("This editor belongs to the user who opened it.", ephemeral=True)
        color = str(self.accent.value or "").strip()
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            return await i.response.send_message("Use a HEX colour such as #5865F2.", ephemeral=True)
        view.layout["accent_color"] = color.upper()
        view.layout["bold_words"] = str(self.bold_words.value or "").strip()
        await i.response.edit_message(embeds=view.preview_embeds(), view=view)


class CreativeView(discord.ui.View):
    """A tier-aware Discord-native Creative Studio with an always-current embed preview."""
    def __init__(self, owner_id, plan, guild_id, headline, description, badge, images, button_label, button_url, requested_reach, button_color="blurple"):
        super().__init__(timeout=900)
        self.owner_id = owner_id
        self.plan = str(plan or "free").lower()
        self.guild_id = guild_id
        self.headline = headline
        self.description = description
        self.badge = badge
        self.images = list(images or [])
        self.button_label = button_label
        self.button_url = button_url
        self.button_color = button_color if button_color in COLORS else "blurple"
        self.requested_reach = requested_reach
        self.layout = {"desc_style": "normal", "headline_position": "top", "accent_color": "#5865F2", "bold_words": ""}
        self.text_size = "normal"
        self.message = None
        self.saved_ad_id = None
        self._build_controls()

    def _build_controls(self):
        features = PLANS[self.plan]["features"]
        if "text_size" in features:
            size = discord.ui.Select(
                placeholder="Headline size · Normal", min_values=1, max_values=1, row=0,
                options=[discord.SelectOption(label=v.title(), value=v, default=v == self.text_size) for v in ("small", "normal", "large")],
            )
            async def size_changed(i):
                if not await self._owner(i): return
                self.text_size = size.values[0]
                size.placeholder = f"Headline size · {self.text_size.title()}"
                for option in size.options: option.default = option.value == self.text_size
                await self._refresh(i)
            size.callback = size_changed
            self.add_item(size)

        if "creative_studio" in features:
            style = discord.ui.Select(
                placeholder="Description style · Normal", min_values=1, max_values=1, row=1,
                options=[discord.SelectOption(label=v.title(), value=v, default=v == "normal") for v in ("normal", "bold", "quote")],
            )
            async def style_changed(i):
                if not await self._owner(i): return
                self.layout["desc_style"] = style.values[0]
                style.placeholder = f"Description style · {self.layout['desc_style'].title()}"
                for option in style.options: option.default = option.value == self.layout["desc_style"]
                await self._refresh(i)
            style.callback = style_changed
            self.add_item(style)

            position = discord.ui.Select(
                placeholder="Headline position · Top", min_values=1, max_values=1, row=2,
                options=[discord.SelectOption(label="Headline at top", value="top", default=True), discord.SelectOption(label="Headline at bottom", value="bottom")],
            )
            async def position_changed(i):
                if not await self._owner(i): return
                self.layout["headline_position"] = position.values[0]
                position.placeholder = f"Headline position · {self.layout['headline_position'].title()}"
                for option in position.options: option.default = option.value == self.layout["headline_position"]
                await self._refresh(i)
            position.callback = position_changed
            self.add_item(position)

            brand = discord.ui.Button(label="Brand settings", style=discord.ButtonStyle.secondary, row=4)
            async def brand_open(i):
                if await self._owner(i): await i.response.send_modal(BrandSettingsModal(self))
            brand.callback = brand_open
            self.add_item(brand)

        if "creative_studio" in features:
            button_style = discord.ui.Select(
                placeholder=f"CTA button colour · {self.button_color.title()}", min_values=1, max_values=1, row=3,
                options=[discord.SelectOption(label=label, value=value, default=value == self.button_color)
                         for value, label in (("blurple", "Blurple"), ("green", "Green"), ("red", "Red"), ("grey", "Grey"))],
            )
            async def button_style_changed(i):
                if not await self._owner(i): return
                self.button_color = button_style.values[0]
                for option in button_style.options:
                    option.default = option.value == self.button_color
                button_style.placeholder = f"CTA button colour · {self.button_color.title()}"
                await self._refresh(i)
            button_style.callback = button_style_changed
            self.add_item(button_style)

        preview = discord.ui.Button(label="Refresh preview", style=discord.ButtonStyle.secondary, row=4)
        async def preview_refresh(i):
            if await self._owner(i): await self._refresh(i)
        preview.callback = preview_refresh
        self.add_item(preview)

        save = discord.ui.Button(label="Save draft", style=discord.ButtonStyle.primary, row=4)
        async def save_draft(i):
            if not await self._owner(i): return
            await i.response.defer(ephemeral=True, thinking=True)
            try:
                ad_id = await self._save()
                await i.followup.send(f"Draft **#{ad_id}** saved. You can edit it in the AdVance dashboard.", ephemeral=True)
                self.stop()
                await self._disable_message()
            except Exception:
                log.exception("Discord draft save failed for ad owner %s", self.owner_id)
                await i.followup.send("The draft could not be saved. Please try again.", ephemeral=True)
        save.callback = save_draft
        self.add_item(save)

        publish = discord.ui.Button(label="Publish now", style=discord.ButtonStyle.success, row=4)
        async def publish_now(i):
            if not await self._owner(i): return
            await i.response.defer(ephemeral=True, thinking=True)
            try:
                ad_id = await self._save()
                await ads_svc.enqueue_push(self.owner_id, ad_id, "discord")
                await i.followup.send(f"Ad **#{ad_id}** saved. Distribution has started across eligible partner servers.", ephemeral=True)
                self.stop()
                await self._disable_message()
            except ads_svc.PushError as exc:
                await i.followup.send(f"Draft **#{self.saved_ad_id}** saved, but it was not published: {exc.msg}", ephemeral=True)
                self.stop()
                await self._disable_message()
            except Exception:
                log.exception("Discord ad publish failed for owner %s", self.owner_id)
                await i.followup.send("Your ad could not be published. Check the dashboard for the saved draft and try again.", ephemeral=True)
        publish.callback = publish_now
        self.add_item(publish)

    async def _owner(self, i):
        if i.user.id == self.owner_id: return True
        await i.response.send_message("This Creative Studio belongs to the user who opened it.", ephemeral=True)
        return False

    async def _refresh(self, i):
        await i.response.edit_message(embeds=self.preview_embeds(), view=self)

    async def _disable_message(self):
        for item in self.children: item.disabled = True
        if self.message:
            try: await self.message.edit(view=self)
            except Exception: pass

    def preview_embeds(self):
        color = str(self.layout.get("accent_color") or "#5865F2")
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color): color = "#5865F2"
        color_value = int(color[1:], 16)
        prefixes = {"small": "### ", "normal": "## ", "large": "# "}
        heading = prefixes.get(self.text_size, "## ") + self.headline
        body = self.description
        style = self.layout.get("desc_style", "normal")
        if body and style == "bold": body = "\n".join(f"**{line}**" if line.strip() else line for line in body.split("\n"))
        if body and style == "quote": body = "\n".join("> " + line for line in body.split("\n"))
        parts = [body, heading] if self.layout.get("headline_position") == "bottom" else [heading, body]
        embed = discord.Embed(color=color_value, description="\n\n".join(part for part in parts if part))
        embed.add_field(name="Target reach", value=f"{self.requested_reach:,}".replace(",", "."), inline=True)
        if self.button_label and self.button_url:
            embed.add_field(name="CTA button", value=f"{self.button_label} · {self.button_color.title()}", inline=True)
        if self.badge: embed.set_author(name=self.badge)
        embed.set_footer(text="Advertisement · AdVance Network")
        if self.images: embed.set_image(url=self.images[0])
        embeds = [embed]
        for image in self.images[1:5]:
            embeds.append(discord.Embed(color=color_value).set_image(url=image))
        return embeds

    async def _save(self):
        if self.saved_ad_id:
            return self.saved_ad_id
        user = await db.pool.fetchrow("SELECT plan,banned FROM users WHERE discord_id=$1", self.owner_id)
        if not user or user["banned"]: raise ValueError("Your AdVance account is unavailable.")
        if user["plan"] != self.plan: raise ValueError("Your plan changed. Please reopen /adcreate.")
        plan = PLANS[self.plan]
        if len(self.images) > plan["max_images"]: raise ValueError(f"Your plan allows up to {plan['max_images']} images.")
        if self.text_size != "normal" and "text_size" not in plan["features"]: raise ValueError("Headline size is not included in your current plan.")
        if self.layout and "creative_studio" not in plan["features"] and self.layout != {"desc_style": "normal", "headline_position": "top", "accent_color": "#5865F2", "bold_words": ""}:
            raise ValueError("Creative Studio is not included in your current plan.")
        if self.button_color != "blurple" and "creative_studio" not in plan["features"]:
            raise ValueError("CTA button colours are included with Creative Studio (Diamond and MAX).")
        origin = await db.pool.fetchrow("SELECT member_count,enabled,banned FROM guilds WHERE guild_id=$1", self.guild_id)
        if not origin or not origin["enabled"] or origin["banned"]: raise ValueError("The source server is not eligible. Check /set-up.")
        max_reach = max(1, int((origin["member_count"] or 0) * plan["reach_mult"]))
        if self.requested_reach < 1 or self.requested_reach > max_reach: raise ValueError(f"Requested reach must be between 1 and {max_reach:,}.")
        self.saved_ad_id = await db.pool.fetchval("""INSERT INTO ads(
            owner_id,guild_id,requested_reach,headline,description,badge,images,button_label,button_url,button_color,text_size,layout,status
        ) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,'draft') RETURNING id""",
            self.owner_id, self.guild_id, self.requested_reach, self.headline, self.description, self.badge,
            self.images, self.button_label, self.button_url, self.button_color, self.text_size, self.layout)
        return self.saved_ad_id


async def _start_adcreate(i: discord.Interaction, image_values):
    user = await db.pool.fetchrow("SELECT plan,banned FROM users WHERE discord_id=$1", i.user.id)
    if not user or user["banned"]:
        return await i.response.send_message(f"Please sign in once at {FRONTEND_URL} to link your AdVance account, then run /adcreate again.", ephemeral=True)
    if not await is_guild_admin(i): return await deny(i)
    guild_row = await db.pool.fetchrow("SELECT * FROM guilds WHERE guild_id=$1", i.guild_id)
    if not guild_row or not guild_row["ad_channel_id"]:
        return await i.response.send_message("Set up this server first with `/set-up` or `/ad-adchannel` and `/ad-adminrole`.", ephemeral=True)
    if (i.guild.member_count or 0) < MIN_MEMBERS:
        return await i.response.send_message(f"This server needs at least {MIN_MEMBERS} members to create network ads.", ephemeral=True)
    if not guild_row["enabled"] or guild_row["banned"]:
        return await i.response.send_message("This server is not ready yet. Check the ad-channel permissions and configured admin role, then run `/set-up` again.", ephemeral=True)
    plan = user["plan"]
    remaining = await ads_svc.cooldown_remaining(i.user.id, plan)
    if remaining > 0:
        return await i.response.send_message(f"Your network cooldown is still active for about {max(1, (remaining + 59) // 60)} more minute(s). Uploads for public network ads are paused during cooldown.", ephemeral=True)
    max_images = PLANS[plan]["max_images"]
    attachments = [a for a in image_values if a is not None]
    if len(attachments) > max_images:
        return await i.response.send_message(f"Your {PLANS[plan]['name']} plan allows up to {max_images} image(s) per ad.", ephemeral=True)
    for attachment in attachments:
        if not str(attachment.content_type or "").lower().startswith("image/"):
            return await i.response.send_message("Only image attachments are allowed.", ephemeral=True)
        if attachment.size > 5 * 1024 * 1024:
            return await i.response.send_message("Each image must be 5 MB or smaller.", ephemeral=True)
    max_reach = max(1, int((i.guild.member_count or MIN_MEMBERS) * PLANS[plan]["reach_mult"]))
    await i.response.send_modal(AdModal(i.user.id, plan, attachments, max_reach))


@app_commands.describe(
    image1="Optional first image",
    image2="Second image (Gold and higher)",
    image3="Third image (Diamond and MAX)",
    image4="Fourth image (Diamond and MAX)",
    image5="Fifth image (Diamond and MAX)",
)
@tree.command(name="adcreate", description="Create an ad with the AdVance Creative Studio")
@app_commands.guild_only()
async def adcreate(
    i: discord.Interaction,
    image1: discord.Attachment | None = None,
    image2: discord.Attachment | None = None,
    image3: discord.Attachment | None = None,
    image4: discord.Attachment | None = None,
    image5: discord.Attachment | None = None,
):
    await _start_adcreate(i, (image1, image2, image3, image4, image5))


@app_commands.describe(
    image1="Optional first image",
    image2="Second image (Gold and higher)",
    image3="Third image (Diamond and MAX)",
    image4="Fourth image (Diamond and MAX)",
    image5="Fifth image (Diamond and MAX)",
)
@tree.command(name="ad-create", description="Create an ad with the AdVance Creative Studio (legacy alias)")
@app_commands.guild_only()
async def ad_create(
    i: discord.Interaction,
    image1: discord.Attachment | None = None,
    image2: discord.Attachment | None = None,
    image3: discord.Attachment | None = None,
    image4: discord.Attachment | None = None,
    image5: discord.Attachment | None = None,
):
    await _start_adcreate(i, (image1, image2, image3, image4, image5))


@tree.command(name="studio", description="Open the Creative Studio in the dashboard (Diamond and MAX)")
async def studio(i: discord.Interaction):
    u = await db.pool.fetchrow("SELECT plan FROM users WHERE discord_id=$1", i.user.id)
    if not u: return await i.response.send_message(f"Bitte zuerst anmelden: {FRONTEND_URL}", ephemeral=True)
    if "creative_studio" not in PLANS[u["plan"]]["features"]:
        return await i.response.send_message(f"Das Creative Studio gibt es ab DIAMOND. Dein Plan: {PLANS[u['plan']]['name']}. Upgrade: {FRONTEND_URL}/dashboard#/account", ephemeral=True)
    v = discord.ui.View(); v.add_item(discord.ui.Button(label="Creative Studio oeffnen", url=f"{FRONTEND_URL}/dashboard#/studio?new=1"))
    await i.response.send_message("Dein Creative Studio ist bereit:", view=v, ephemeral=True)

@tree.command(name="autopublish", description="MAX only: manage automatic publishing")
@app_commands.choices(action=[app_commands.Choice(name=a, value=a) for a in ("start", "pause", "resume", "stop")])
async def autopublish(i: discord.Interaction, action: app_commands.Choice[str], ad_id: int, interval_minutes: int | None = None):
    u = await db.pool.fetchrow("SELECT * FROM users WHERE discord_id=$1", i.user.id)
    if not u: return await i.response.send_message(f"Bitte zuerst anmelden: {FRONTEND_URL}", ephemeral=True)
    plan = PLANS[u["plan"]]
    if "autopublish" not in plan["features"]: return await i.response.send_message("AutoPublish ist nur fuer MAX verfuegbar.", ephemeral=True)
    ad = await db.pool.fetchrow("SELECT id,is_private,status FROM ads WHERE id=$1 AND owner_id=$2 AND status<>'removed'", ad_id, i.user.id)
    if not ad or ad["is_private"]: return await i.response.send_message("Oeffentliche Anzeige nicht gefunden.", ephemeral=True)
    a = action.value
    if a in ("start", "resume") and ad["status"] != "active":
        return await i.response.send_message("AutoPublish funktioniert nur mit einer aktiven Anzeige. Bitte veröffentliche oder setze die Anzeige zuerst fort.", ephemeral=True)
    if a == "start":
        iv = interval_minutes or plan["cooldown_min"]
        if iv < plan["cooldown_min"]: return await i.response.send_message(f"Mindestintervall: {plan['cooldown_min']} Min.", ephemeral=True)
        await db.pool.execute("""INSERT INTO autopublish(user_id,ad_id,interval_minutes) VALUES($1,$2,$3)
            ON CONFLICT (ad_id) DO UPDATE SET interval_minutes=$3, active=true, next_run=now(), last_error=NULL""", i.user.id, ad_id, iv)
        msg = f"AutoPublish gestartet (alle {iv} Min)."
    else:
        if a == "stop": await db.pool.execute("DELETE FROM autopublish WHERE ad_id=$1 AND user_id=$2", ad_id, i.user.id)
        else: await db.pool.execute("UPDATE autopublish SET active=$3, next_run=now() WHERE ad_id=$1 AND user_id=$2", ad_id, i.user.id, a == "resume")
        msg = {"pause": "AutoPublish pausiert.", "resume": "AutoPublish fortgesetzt.", "stop": "AutoPublish entfernt."}[a]
    await i.response.send_message(msg, ephemeral=True)

# ---------- Restored command surface from the original AdVance release ----------
async def _configure_discord_server(i: discord.Interaction, channel: discord.TextChannel, admin_role: discord.Role):
    if not i.guild or not await is_guild_admin(i):
        if i.guild: await deny(i)
        else: await i.response.send_message("Use this command inside a Discord server.", ephemeral=True)
        return
    if admin_role.managed or admin_role.id == i.guild.id:
        return await i.response.send_message("Choose a normal server role, not @everyone or a managed integration role.", ephemeral=True)
    perms = channel.permissions_for(i.guild.me)
    missing = [name for name, ok in (("View channel", perms.view_channel), ("Send messages", perms.send_messages), ("Embed links", perms.embed_links)) if not ok]
    if missing:
        return await i.response.send_message(f"I cannot use {channel.mention} yet. Missing permissions: {', '.join(missing)}.", ephemeral=True)
    await db.pool.execute("""INSERT INTO guilds(guild_id,name,member_count,ad_channel_id,admin_role_id,bot_present)
        VALUES($1,$2,$3,$4,$5,true)
        ON CONFLICT(guild_id) DO UPDATE SET name=$2,member_count=$3,ad_channel_id=$4,admin_role_id=$5,bot_present=true""",
        i.guild.id, i.guild.name, i.guild.member_count or 0, channel.id, admin_role.id)
    problems = await refresh_guild(i.guild)
    ready = not problems
    await i.response.send_message(
        f"**AdVance setup saved.**\nAd channel: {channel.mention}\nCreator role: {admin_role.mention}\nStatus: **{'READY' if ready else 'NEEDS ATTENTION'}**" +
        ("\nAll live checks passed. Your server can participate in the network." if ready else "\n" + "\n".join(f"• {p}" for p in problems)),
        ephemeral=True,
    )


@app_commands.describe(channel="The channel where partner ads are published", admin_role="The role allowed to create AdVance ads")
@tree.command(name="set-up", description="Configure your AdVance ad channel and creator role")
@app_commands.guild_only()
async def set_up(i: discord.Interaction, channel: discord.TextChannel, admin_role: discord.Role):
    await _configure_discord_server(i, channel, admin_role)


async def _send_botinfo(i: discord.Interaction):
    embed = discord.Embed(
        title="AdVance · Discord Ad Network",
        description=f"Connect your server to a shared advertising network. AdVance checks eligibility and permissions before distributing an ad to verified partner servers.\n\nMinimum source and partner size: **{MIN_MEMBERS}+ members**.",
        color=0x5865F2,
    )
    embed.add_field(name="FREE · €0/month", value="Fair Trades · 2× reach · 3-hour cooldown · 1 image · standard layout · unlimited ads/day", inline=False)
    embed.add_field(name="GOLD · €2.99/month", value="2.5× reach · 2-hour cooldown · 2 images · headline size controls · Private Ads", inline=False)
    embed.add_field(name="DIAMOND · €5.99/month", value="3× reach · 90-minute cooldown · 5 images · Creative Studio, live preview, text styles, headline position and custom colours", inline=False)
    embed.add_field(name="MAX · €7.99/month", value="3.5× reach · 1-hour cooldown · 5 images · all Creative Studio tools · scheduled AutoPublish", inline=False)
    embed.add_field(name="Website", value=f"[Open AdVance]({FRONTEND_URL})", inline=False)
    await i.response.send_message(embed=embed, ephemeral=True)


@tree.command(name="advance-botinfo", description="Show what AdVance does and how its plans work")
async def advance_botinfo(i: discord.Interaction):
    await _send_botinfo(i)

@tree.command(name="ad-upgrade", description="Compare AdVance plans and manage your subscription")
async def ad_upgrade(i: discord.Interaction):
    view = discord.ui.View(timeout=120)
    view.add_item(discord.ui.Button(label="Compare plans", style=discord.ButtonStyle.link, url=f"{FRONTEND_URL}/dashboard#/account"))
    await i.response.send_message("Review Free, Gold, Diamond and MAX. Plan changes are confirmed through Stripe and applied by the backend webhook.", view=view, ephemeral=True)


@tree.command(name="ad-private", description="Open your dashboard's Private Ads workspace")
async def ad_private(i: discord.Interaction):
    user = await db.pool.fetchrow("SELECT plan FROM users WHERE discord_id=$1", i.user.id)
    if not user:
        return await i.response.send_message(f"Sign in to AdVance first: {FRONTEND_URL}", ephemeral=True)
    if "private_ads" not in PLANS[user["plan"]]["features"]:
        return await i.response.send_message(f"Private Ads are included with Gold, Diamond and MAX. Your current plan is {PLANS[user['plan']]['name']}. Upgrade: {FRONTEND_URL}/dashboard#/account", ephemeral=True)
    view = discord.ui.View(timeout=120)
    view.add_item(discord.ui.Button(label="Open Private Ads", style=discord.ButtonStyle.link, url=f"{FRONTEND_URL}/dashboard#/private"))
    await i.response.send_message("Private Ads stay inside your dashboard and are never published to the public network.", view=view, ephemeral=True)


async def _owned_public_ad(i: discord.Interaction, ad_id: int):
    if not i.guild_id:
        return None
    return await db.pool.fetchrow(
        "SELECT * FROM ads WHERE id=$1 AND owner_id=$2 AND guild_id=$3 AND NOT is_private AND status<>'removed'",
        ad_id, i.user.id, i.guild_id,
    )


async def _discord_start_ad(i: discord.Interaction, ad_id: int):
    ad = await _owned_public_ad(i, ad_id)
    if not ad:
        return await i.response.send_message("I could not find one of your public ads in this server. Use `/ad campaigns` to see your ads.", ephemeral=True)
    await i.response.defer(ephemeral=True, thinking=True)
    try:
        result = await ads_svc.enqueue_push(i.user.id, ad_id, "discord")
        await i.followup.send(f"Ad **#{ad_id}** was queued for verified network distribution (push #{result['push_id']}).", ephemeral=True)
    except ads_svc.PushError as exc:
        await i.followup.send(f"Could not publish ad **#{ad_id}**: {exc.msg}", ephemeral=True)


async def _discord_stop_ad(i: discord.Interaction, ad_id: int):
    ad = await _owned_public_ad(i, ad_id)
    if not ad:
        return await i.response.send_message("I could not find one of your public ads in this server.", ephemeral=True)
    await db.pool.execute("UPDATE ads SET status='paused' WHERE id=$1 AND owner_id=$2", ad_id, i.user.id)
    await db.pool.execute("UPDATE autopublish SET active=false,last_error='Ad paused' WHERE ad_id=$1 AND user_id=$2", ad_id, i.user.id)
    await i.response.send_message(f"Ad **#{ad_id}** is paused. Scheduled AutoPublish was paused too.", ephemeral=True)


class DiscordEditAdModal(discord.ui.Modal, title="Edit AdVance campaign"):
    headline = discord.ui.TextInput(label="Headline", max_length=80, required=True)
    description = discord.ui.TextInput(label="Ad text", style=discord.TextStyle.paragraph, max_length=500, required=False)
    requested_reach = discord.ui.TextInput(label="Target reach", max_length=10, required=True)

    def __init__(self, ad):
        super().__init__(timeout=300)
        self.ad_id = int(ad["id"])
        self.headline.default = str(ad["headline"] or "")[:80]
        self.description.default = str(ad["description"] or "")[:500]
        self.requested_reach.default = str(ad["requested_reach"] or 1)

    async def on_submit(self, i: discord.Interaction):
        ad = await _owned_public_ad(i, self.ad_id)
        if not ad:
            return await i.response.send_message("This campaign is no longer available to edit.", ephemeral=True)
        try:
            requested = int(str(self.requested_reach.value).replace(",", "").strip())
        except (TypeError, ValueError):
            return await i.response.send_message("Target reach must be a whole number.", ephemeral=True)
        user = await db.pool.fetchrow("SELECT plan FROM users WHERE discord_id=$1", i.user.id)
        origin = await db.pool.fetchrow("SELECT member_count,enabled,banned FROM guilds WHERE guild_id=$1", i.guild_id)
        if not user or not origin or not origin["enabled"] or origin["banned"]:
            return await i.response.send_message("Your account or source server is not eligible. Check the AdVance dashboard.", ephemeral=True)
        max_reach = max(1, int((origin["member_count"] or 0) * PLANS[user["plan"]]["reach_mult"]))
        if requested < 1 or requested > max_reach:
            return await i.response.send_message(f"Your plan allows a target from 1 to {max_reach:,} members here.".replace(",", "."), ephemeral=True)
        await db.pool.execute("UPDATE ads SET headline=$3,description=$4,requested_reach=$5 WHERE id=$1 AND owner_id=$2", self.ad_id, i.user.id, str(self.headline.value).strip(), str(self.description.value or "").strip(), requested)
        await i.response.send_message(f"Campaign **#{self.ad_id}** updated. Existing Discord placements are unchanged; the new creative is used on the next publish.", ephemeral=True)


# /ad commands: server status, campaign list, start/stop and per-ad reporting.
ad_group = app_commands.Group(name="ad", description="AdVance server and campaign controls")


@ad_group.command(name="setup", description="Configure the channel and creator role in one step")
@app_commands.describe(channel="The channel where partner ads are published", admin_role="The role allowed to create AdVance ads")
@app_commands.guild_only()
async def ad_setup(i: discord.Interaction, channel: discord.TextChannel, admin_role: discord.Role):
    await _configure_discord_server(i, channel, admin_role)


async def _send_ad_help(i: discord.Interaction):
    text = (
        "**Server setup**\n`/set-up` or `/ad setup` · configure channel and creator role\n"
        "`/ad-adchannel` · change the partner-ad channel\n`/ad-adminrole` · change the creator role\n\n"
        "**Campaigns**\n`/adcreate` or `/ad-create` · create and preview an ad\n"
        "`/ad campaigns` · list your campaigns\n`/ad start` · publish an ad\n`/ad stop` · pause an ad\n`/ad stats` · view performance\n"
        "`/ad-edit start|stop|edit` · control or edit an existing ad\n`/ad-push` · manual republish\n"
        "**Account**\n`/ad-register` · account link status · `/ad-upgrade` · plans · `/ad-private` · Private Ads\n"
        "`/studio` · Creative Studio · `/autopublish` · MAX automation · `/ad-dashboard` · workspace snapshot\n"
        "`/advance-botinfo` · network and plan overview · `/ad-vance info|commands` · information and this command guide"
    )
    await i.response.send_message(text, ephemeral=True)


@ad_group.command(name="help", description="Show the AdVance command guide")
async def ad_help(i: discord.Interaction):
    await _send_ad_help(i)

@ad_group.command(name="status", description="Show the setup and ad status of this server")
@app_commands.guild_only()
async def ad_status(i: discord.Interaction):
    row = await db.pool.fetchrow("SELECT * FROM guilds WHERE guild_id=$1", i.guild_id)
    if not row:
        return await i.response.send_message(f"AdVance is not configured here yet. Run `/set-up`. Minimum size: {MIN_MEMBERS}+ members.", ephemeral=True)
    active = await db.pool.fetchval("SELECT count(*) FROM ads WHERE owner_id=$1 AND guild_id=$2 AND status='active' AND NOT is_private", i.user.id, i.guild_id)
    channel = i.guild.get_channel(row["ad_channel_id"]) if row["ad_channel_id"] else None
    role = i.guild.get_role(row["admin_role_id"]) if row["admin_role_id"] else None
    state = "READY" if row["enabled"] and not row["banned"] else "NEEDS ATTENTION"
    details = "\n".join(f"• {x}" for x in (row["problems"] or [])) or "All network checks passed."
    await i.response.send_message(
        f"**{i.guild.name} · {state}**\nMembers: **{fmt_discord(i.guild.member_count or 0)}** · Minimum: **{MIN_MEMBERS}+**\nAd channel: **{channel.mention if channel else 'not set'}**\nCreator role: **{role.mention if role else 'not set'}**\nYour active ads: **{active}**\n\n{details}",
        ephemeral=True,
    )


@ad_group.command(name="campaigns", description="List your public ads in this server")
@app_commands.guild_only()
async def ad_campaigns(i: discord.Interaction):
    rows = await db.pool.fetch("SELECT id,headline,status,requested_reach,created_at FROM ads WHERE owner_id=$1 AND guild_id=$2 AND NOT is_private AND status<>'removed' ORDER BY created_at DESC LIMIT 10", i.user.id, i.guild_id)
    if not rows:
        return await i.response.send_message("No ads yet. Create one with `/adcreate`.", ephemeral=True)
    lines = [f"`#{r['id']}` **{r['headline'][:65]}** · {r['status']} · target {fmt_discord(r['requested_reach'] or 0)}" for r in rows]
    await i.response.send_message("**Your recent AdVance ads**\n" + "\n".join(lines), ephemeral=True)


@ad_group.command(name="start", description="Publish one of your ads to the verified network")
@app_commands.describe(ad_id="The ad ID shown by /ad campaigns")
@app_commands.guild_only()
async def ad_start(i: discord.Interaction, ad_id: int):
    await _discord_start_ad(i, ad_id)


@ad_group.command(name="stats", description="Show placements, delivered reach and clicks for one ad")
@app_commands.describe(ad_id="The ad ID shown by /ad campaigns")
@app_commands.guild_only()
async def ad_stats(i: discord.Interaction, ad_id: int):
    ad = await _owned_public_ad(i, ad_id)
    if not ad:
        return await i.response.send_message("I could not find one of your public ads in this server.", ephemeral=True)
    stats = await db.pool.fetchrow("""SELECT count(*) FILTER (WHERE status='sent')::int AS placements,
        COALESCE(sum(reach) FILTER (WHERE status='sent'),0)::bigint AS reach,
        count(DISTINCT target_guild_id) FILTER (WHERE status='sent')::int AS servers
        FROM publications WHERE ad_id=$1""", ad_id)
    clicks = await db.pool.fetchval("SELECT count(*) FROM ad_clicks WHERE ad_id=$1", ad_id)
    await i.response.send_message(
        f"**{ad['headline']} · #{ad_id}**\nStatus: **{ad['status']}**\nRequested reach: **{fmt_discord(ad['requested_reach'] or 0)}**\nSuccessful placements: **{stats['placements']}**\nPartner servers: **{stats['servers']}**\nEstimated delivered reach: **{fmt_discord(stats['reach'])}**\nClicks: **{clicks}**",
        ephemeral=True,
    )


@ad_group.command(name="stop", description="Pause one of your ads and its scheduled AutoPublish")
@app_commands.describe(ad_id="The ad ID shown by /ad campaigns")
@app_commands.guild_only()
async def ad_stop(i: discord.Interaction, ad_id: int):
    await _discord_stop_ad(i, ad_id)


# /ad-edit keeps the original start/stop/edit workflow without relying on the old database.
ad_edit_group = app_commands.Group(name="ad-edit", description="Start, stop or edit an AdVance ad")


@ad_edit_group.command(name="start", description="Publish an existing ad")
@app_commands.describe(ad_id="The ad ID shown by /ad campaigns")
@app_commands.guild_only()
async def ad_edit_start(i: discord.Interaction, ad_id: int):
    await _discord_start_ad(i, ad_id)


@ad_edit_group.command(name="stop", description="Pause an existing ad")
@app_commands.describe(ad_id="The ad ID shown by /ad campaigns")
@app_commands.guild_only()
async def ad_edit_stop(i: discord.Interaction, ad_id: int):
    await _discord_stop_ad(i, ad_id)


@ad_edit_group.command(name="edit", description="Edit the headline, text and target reach of an ad")
@app_commands.describe(ad_id="The ad ID shown by /ad campaigns")
@app_commands.guild_only()
async def ad_edit_edit(i: discord.Interaction, ad_id: int):
    ad = await _owned_public_ad(i, ad_id)
    if not ad:
        return await i.response.send_message("I could not find one of your public ads in this server.", ephemeral=True)
    await i.response.send_modal(DiscordEditAdModal(ad))


# /ad-vance help and info commands.
ad_vance_group = app_commands.Group(name="ad-vance", description="AdVance information and command reference")


@ad_vance_group.command(name="info", description="Explain the AdVance network and plans")
async def ad_vance_info(i: discord.Interaction):
    await _send_botinfo(i)


@ad_vance_group.command(name="commands", description="List all AdVance Discord commands")
async def ad_vance_commands(i: discord.Interaction):
    await _send_ad_help(i)


@tree.command(name="ad-dashboard", description="Open your AdVance dashboard and a server snapshot")
async def ad_dashboard(i: discord.Interaction):
    user = await db.pool.fetchrow("SELECT plan FROM users WHERE discord_id=$1", i.user.id)
    if not user:
        return await i.response.send_message(f"Sign in to AdVance first: {FRONTEND_URL}", ephemeral=True)
    guild_line = "Direct messages · use the website for your connected servers"
    active_ads = await db.pool.fetchval("SELECT count(*) FROM ads WHERE owner_id=$1 AND status='active' AND NOT is_private", i.user.id)
    pending = await db.pool.fetchval("SELECT count(*) FROM reports WHERE status='open' AND ad_id IN (SELECT id FROM ads WHERE owner_id=$1)", i.user.id)
    if i.guild_id:
        g = await db.pool.fetchrow("SELECT name,member_count,enabled,ad_channel_id,admin_role_id,problems FROM guilds WHERE guild_id=$1", i.guild_id)
        if g:
            guild_line = f"**{g['name']}** · {g['member_count']} members · {'Ready' if g['enabled'] else 'Needs setup'}"
    embed = discord.Embed(title="AdVance Workspace", description="Your live account snapshot. Open the dashboard for the full campaign editor, reports and analytics.", color=0x5865F2)
    embed.add_field(name="Plan", value=PLANS[user["plan"]]["name"], inline=True)
    embed.add_field(name="Active public ads", value=str(active_ads), inline=True)
    embed.add_field(name="Open reports", value=str(pending), inline=True)
    embed.add_field(name="Current server", value=guild_line, inline=False)
    view = discord.ui.View(timeout=120)
    view.add_item(discord.ui.Button(label="Open Dashboard", style=discord.ButtonStyle.link, url=f"{FRONTEND_URL}/dashboard"))
    view.add_item(discord.ui.Button(label="Create ad", style=discord.ButtonStyle.link, url=f"{FRONTEND_URL}/dashboard#/studio"))
    await i.response.send_message(embed=embed, view=view, ephemeral=True)


@tree.command(name="ad-push", description="Manually republish one of your public ads using your plan cooldown")
@app_commands.describe(ad_id="The ad ID shown by /ad campaigns")
@app_commands.guild_only()
async def ad_push(i: discord.Interaction, ad_id: int):
    await _discord_start_ad(i, ad_id)


def fmt_discord(value):
    try: return f"{int(value or 0):,}".replace(",", ".")
    except (TypeError, ValueError): return "0"


# Register restored groups once, using the current PostgreSQL-backed services.
tree.add_command(ad_group)
tree.add_command(ad_edit_group)
tree.add_command(ad_vance_group)
