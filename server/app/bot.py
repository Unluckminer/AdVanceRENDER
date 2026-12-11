import asyncio, logging, re
import discord
from discord import app_commands
from . import database as db
from .config import MIN_MEMBERS, PLANS, FRONTEND_URL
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
    parts = [desc, head] if lay.get("headline_position") == "bottom" else [head, desc]
    url = FRONTEND_URL or "https://discord.com"
    e = discord.Embed(url=url, color=0x2B2D31, description="\n\n".join(x for x in parts if x))
    if ad["badge"]: e.set_author(name=ad["badge"])
    e.set_footer(text="Anzeige - AdVance Netzwerk")
    imgs = ad["images"] or []
    embeds = [e]
    if imgs:
        e.set_image(url=imgs[0])
        for u in imgs[1:5]: embeds.append(discord.Embed(url=url, color=0x2B2D31).set_image(url=u))
    v = discord.ui.View(timeout=None)
    if ad["button_label"] and ad["button_url"]:
        v.add_item(discord.ui.Button(label=ad["button_label"], style=discord.ButtonStyle.secondary, custom_id=f"adv_click:{ad_id}"))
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
    if i.type == discord.InteractionType.component:
        cid = (i.data or {}).get("custom_id", "")
        m = re.fullmatch(r"adv_report:(\d+)", cid)
        if m: return await i.response.send_modal(ReportModal(int(m.group(1))))
        m = re.fullmatch(r"adv_click:(\d+)", cid)
        if m: await handle_click(i, int(m.group(1)))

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

class AdModal(discord.ui.Modal, title="Neue Anzeige"):
    headline = discord.ui.TextInput(label="Headline", max_length=80)
    description = discord.ui.TextInput(label="Beschreibung", style=discord.TextStyle.paragraph, required=False, max_length=500)
    btn_label = discord.ui.TextInput(label="Button-Text (optional)", required=False, max_length=32)
    btn_url = discord.ui.TextInput(label="Button-Link https:// (optional)", required=False, max_length=300)
    image = discord.ui.TextInput(label="Bild-URL https:// (optional)", required=False, max_length=400)
    def __init__(self, badge, color, size="normal", layout=None): super().__init__(); self.badge, self.color, self.size, self.layout = badge, color, size, layout
    async def on_submit(self, i: discord.Interaction):
        url, img, lbl = str(self.btn_url).strip(), str(self.image).strip(), str(self.btn_label).strip()
        if (url and not url.startswith("https://")) or (img and not img.startswith("https://")) or (url and not lbl) or (lbl and not url):
            return await i.response.send_message("Button braucht Text UND https-Link; Bild muss eine https-URL sein.", ephemeral=True)
        ad_id = await db.pool.fetchval("""INSERT INTO ads(owner_id,guild_id,headline,description,badge,images,button_label,button_url,button_color,text_size,layout)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11) RETURNING id""", i.user.id, i.guild_id, str(self.headline), str(self.description), self.badge,
            [img] if img else [], lbl or None, url or None, self.color, self.size, self.layout)
        await i.response.send_message(f"Anzeige #{ad_id} gespeichert.", view=PublishView(i.user.id, ad_id), ephemeral=True)

class PublishView(discord.ui.View):
    def __init__(self, uid, ad_id): super().__init__(timeout=900); self.uid, self.ad_id = uid, ad_id
    @discord.ui.button(label="Jetzt veroeffentlichen", style=discord.ButtonStyle.green)
    async def pub(self, i: discord.Interaction, b: discord.ui.Button):
        if i.user.id != self.uid: return await i.response.send_message("Nicht deine Anzeige.", ephemeral=True)
        try:
            await ads_svc.enqueue_push(self.uid, self.ad_id, "discord"); msg = "Veroeffentlichung gestartet."
        except ads_svc.PushError as e: msg = e.msg
        await i.response.send_message(msg, ephemeral=True)

def _ch(*vals): return [app_commands.Choice(name=v.title(), value=v) for v in vals]

@tree.command(name="adcreate", description="Create a new ad (Gold+: text size, Diamond+: Creative Studio options)")
@app_commands.guild_only()
@app_commands.choices(badge=[app_commands.Choice(name=b, value=b) for b in BADGES], text_size=_ch("small", "normal", "large"),
                      desc_style=_ch("normal", "bold", "quote"), headline_position=_ch("top", "bottom"))
async def adcreate(i: discord.Interaction, badge: app_commands.Choice[str] | None = None, text_size: app_commands.Choice[str] | None = None,
                   desc_style: app_commands.Choice[str] | None = None, headline_position: app_commands.Choice[str] | None = None):
    u = await db.pool.fetchrow("SELECT plan FROM users WHERE discord_id=$1", i.user.id)
    if not u: return await i.response.send_message(f"Bitte zuerst anmelden: {FRONTEND_URL} (Start with Discord), danach nochmal /adcreate.", ephemeral=True)
    if not await is_guild_admin(i): return await deny(i)
    feats = PLANS[u["plan"]]["features"]
    size = text_size.value if text_size else "normal"
    lay = {}
    if desc_style and desc_style.value != "normal": lay["desc_style"] = desc_style.value
    if headline_position and headline_position.value != "top": lay["headline_position"] = headline_position.value
    if size != "normal" and "text_size" not in feats: return await i.response.send_message("Die Textgroesse gibt es ab GOLD. Du kannst die Anzeige ohne diese Option erstellen.", ephemeral=True)
    if lay and "creative_studio" not in feats: return await i.response.send_message("Fett, Zitat-Stil und Headline-Position (Creative Studio) gibt es ab DIAMOND. Lass die Optionen weg oder upgrade im Dashboard.", ephemeral=True)
    await i.response.send_modal(AdModal(badge.value if badge else None, "blurple", size, lay or None))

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
    ad = await db.pool.fetchrow("SELECT id,is_private FROM ads WHERE id=$1 AND owner_id=$2 AND status<>'removed'", ad_id, i.user.id)
    if not ad or ad["is_private"]: return await i.response.send_message("Oeffentliche Anzeige nicht gefunden.", ephemeral=True)
    a = action.value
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
