import os

def _e(k, d=""):
    return os.environ.get(k, d).strip().strip('"').strip("'")

def _opt_int(k):
    v = _e(k)
    return int(v) if v.isdigit() else None

DB_URL = _e("SUPABASE_DB_URL")
BOT_TOKEN = _e("DISCORD_BOT_TOKEN")
CLIENT_ID = _e("DISCORD_CLIENT_ID")
CLIENT_SECRET = _e("DISCORD_CLIENT_SECRET")
REDIRECT_URI = _e("DISCORD_REDIRECT_URI")
SESSION_SECRET = _e("SESSION_SECRET")
FRONTEND_URL = (_e("FRONTEND_URL") or _e("WEB_BASE_URL")).rstrip("/")
BACKEND_URL = (_e("BACKEND_URL") or _e("API_BASE_URL")).rstrip("/")
BOT_INVITE_URL = _e("BOT_INVITE_URL")
TURNSTILE_SITE_KEY = _e("TURNSTILE_SITE_KEY")
TURNSTILE_SECRET_KEY = _e("TURNSTILE_SECRET_KEY")
STRIPE_SECRET_KEY = _e("STRIPE_SECRET_KEY")
STRIPE_WEBHOOK_SECRET = _e("STRIPE_WEBHOOK_SECRET")
STRIPE_PORTAL_CONFIG = _e("STRIPE_BILLING_PORTAL_CONFIGURATION_ID")
ADMIN_IDS = {int(x) for x in _e("ADMIN_DISCORD_IDS").replace(" ", "").split(",") if x.isdigit()}
SUPABASE_URL = _e("SUPABASE_URL").rstrip("/")
SUPABASE_SERVICE_KEY = _e("SUPABASE_SERVICE_KEY")
SUPABASE_BUCKET = _e("SUPABASE_BUCKET", "ad-media")
SESSION_TTL_DAYS = int(_e("SESSION_TTL_DAYS", "30"))

# Feste Regeln
MIN_MEMBERS = 51
MAX_HEADLINE, MAX_DESCRIPTION = 80, 500
PER_GUILD_PER_DAY = int(_e("ADS_PER_SERVER_PER_DAY", "3"))   # max. Fremdanzeigen pro Zielserver/Tag
_cap = _e("REACH_HARD_CAP_FACTOR")                           # optional, z.B. 2 -> nie mehr als 2x Mitglieder
REACH_HARD_CAP_FACTOR = float(_cap) if _cap else None

# Zentrale Plan-Definition (einzige Quelle der Wahrheit).
# daily_ads = None -> noch nicht festgelegt (unbegrenzt). Per Env DAILY_ADS_FREE/GOLD/DIAMOND/MAX setzbar.
_B = ["private_ads"]
PLANS = {
    "free":    dict(name="FREE / FAIR TRADES", price_cents=0,   reach_mult=2.0, cooldown_min=180, max_images=1, daily_ads=_opt_int("DAILY_ADS_FREE"),    features=[]),
    "gold":    dict(name="GOLD",    price_cents=299, reach_mult=2.5, cooldown_min=120, max_images=2, daily_ads=_opt_int("DAILY_ADS_GOLD"),    features=_B + ["text_size"]),
    "diamond": dict(name="DIAMOND", price_cents=599, reach_mult=3.0, cooldown_min=90,  max_images=5, daily_ads=_opt_int("DAILY_ADS_DIAMOND"), features=_B + ["text_size", "creative_studio"]),
    "max":     dict(name="MAX",     price_cents=799, reach_mult=3.5, cooldown_min=60,  max_images=5, daily_ads=_opt_int("DAILY_ADS_MAX"),     features=_B + ["text_size", "creative_studio", "autopublish"]),
}
STRIPE_PRICES = {
    "gold": _e("STRIPE_GOLD_PRICE_ID") or _e("STRIPE_PRICE_GOLD"),
    "diamond": _e("STRIPE_DIAMOND_PRICE_ID") or _e("STRIPE_PRICE_DIAMOND"),
    "max": _e("STRIPE_MAX_PRICE_ID") or _e("STRIPE_PRICE_MAX"),
}
REQUIRED = ["SUPABASE_DB_URL", "DISCORD_BOT_TOKEN", "DISCORD_CLIENT_ID", "DISCORD_CLIENT_SECRET", "DISCORD_REDIRECT_URI",
            "SESSION_SECRET", "TURNSTILE_SECRET_KEY", "STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET", "ADMIN_DISCORD_IDS", "SUPABASE_URL", "SUPABASE_SERVICE_KEY"]
def missing_config():
    m = [k for k in REQUIRED if not _e(k)]
    if not FRONTEND_URL: m.append("FRONTEND_URL/WEB_BASE_URL")
    if not BACKEND_URL: m.append("BACKEND_URL/API_BASE_URL")
    m += [f"STRIPE_{p.upper()}_PRICE_ID" for p, v in STRIPE_PRICES.items() if not v]
    return m
