from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

# Wispbyte can run the service with /home/container as CWD, while direct
# launches may use the project/server directory. Load an existing .env from
# all common locations; real environment variables always take precedence.
_env_candidates = [
    Path.cwd() / ".env",
    Path(__file__).resolve().parents[1] / ".env",
    Path(__file__).resolve().parents[2] / ".env",
    Path("/home/container/.env"),
]
for _env_path in _env_candidates:
    if _env_path.is_file():
        load_dotenv(_env_path, override=False)


def _env(*names: str, default: str = "") -> str:
    """Read a setting robustly from the process environment.

    Wispbyte normally exposes variables verbatim, but panel edits can leave
    accidental whitespace around keys/values. Treat variable names as
    case-insensitive and normalized as a defensive measure.
    """
    requested = {name.strip().upper() for name in names}
    for raw_key, raw_value in os.environ.items():
        if raw_key.strip().upper() in requested:
            value = str(raw_value).strip().strip('"').strip("'").strip()
            if value:
                return value
    return default


def get_discord_token() -> str:
    """Resolve the Discord bot token at runtime, not only at module import."""
    # Re-read .env files in case Wispbyte starts with the environment injected
    # after the first import or the file was edited between restarts.
    for env_path in _env_candidates:
        if env_path.is_file():
            load_dotenv(env_path, override=False)
    return _env("DISCORD_BOT_TOKEN", "DISCORD_TOKEN", "BOT_TOKEN", "TOKEN")


# Accept the canonical key plus common legacy Wispbyte names.
DISCORD_BOT_TOKEN = _env("DISCORD_BOT_TOKEN", "DISCORD_TOKEN", "BOT_TOKEN", "TOKEN")
DISCORD_CLIENT_ID = _env("DISCORD_CLIENT_ID", "CLIENT_ID", default="1555231607432945806")
DISCORD_CLIENT_SECRET = _env("DISCORD_CLIENT_SECRET", "CLIENT_SECRET")

# Production defaults. Override with environment variables for another deployment.
API_BASE_URL = os.getenv("API_BASE_URL", "https://advance-iom8.onrender.com").rstrip("/")
WEB_BASE_URL = os.getenv("WEB_BASE_URL", "https://dashboard.advancebot.workers.dev").rstrip("/")
OAUTH_REDIRECT_URI = os.getenv("DISCORD_REDIRECT_URI", f"{API_BASE_URL}/auth/callback").rstrip("/")
WISPBYTE_RELAY_SECRET = os.getenv("WISPBYTE_RELAY_SECRET", "").strip()

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8080"))
OPEN_BROWSER = os.getenv("OPEN_BROWSER", "0") == "1"
SERVE_FRONTEND = os.getenv("SERVE_FRONTEND", "0") == "1"
SESSION_SECRET = os.getenv("SESSION_SECRET", "change-me-now")
DB_PATH = os.getenv("DB_PATH", "data/advance.db")

BOT_NAME = os.getenv("BOT_NAME", "AdVance")
# Minimum size for servers participating in AdVance.
# TESTING: temporarily set MIN_MEMBERS=5 in Render/Wispbyte environment variables.
MIN_MEMBERS = max(1, int(os.getenv("MIN_MEMBERS", "50")))
AD_COOLDOWN_MINUTES = int(os.getenv("AD_COOLDOWN_MINUTES", "360"))
# Per-plan daily manual publishing allowance (campaign pushes, not partner deliveries).
DAILY_PUSH_LIMITS = {"free": 3, "gold": 10, "diamond": 20, "max": 30}
ADS_PER_SERVER_PER_DAY = int(os.getenv("ADS_PER_SERVER_PER_DAY", "3"))
CAMPAIGN_MAX_TITLE = int(os.getenv("CAMPAIGN_MAX_TITLE", "80"))
CAMPAIGN_MAX_DESCRIPTION = int(os.getenv("CAMPAIGN_MAX_DESCRIPTION", "1000"))
MAX_PLACEMENTS = int(os.getenv("MAX_PLACEMENTS", "25"))
FREE_MAX_REACH_MULTIPLIER = int(os.getenv("FREE_MAX_REACH_MULTIPLIER", "2"))
GOLD_MAX_REACH_MULTIPLIER = float(os.getenv("GOLD_MAX_REACH_MULTIPLIER", "2.5"))
DIAMOND_MAX_REACH_MULTIPLIER = float(os.getenv("DIAMOND_MAX_REACH_MULTIPLIER", "3"))
MAX_MAX_REACH_MULTIPLIER = float(os.getenv("MAX_MAX_REACH_MULTIPLIER", "3.5"))

GOLD_PRICE_CENTS = int(os.getenv("GOLD_PRICE_CENTS", "299"))
DIAMOND_PRICE_CENTS = int(os.getenv("DIAMOND_PRICE_CENTS", "599"))
MAX_PRICE_CENTS = int(os.getenv("MAX_PRICE_CENTS", "799"))
PRIVATE_AD_BASE_CENTS = int(os.getenv("PRIVATE_AD_BASE_CENTS", "49"))
PRIVATE_AD_PER_100_CENTS = int(os.getenv("PRIVATE_AD_PER_100_CENTS", "25"))

STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "").strip()
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
STRIPE_CURRENCY = os.getenv("STRIPE_CURRENCY", "eur").lower()
# Stable recurring Price IDs used for hosted, customer-confirmed plan switches.
# Keep them in the same Stripe mode (test/live) as STRIPE_SECRET_KEY.
STRIPE_GOLD_PRICE_ID = os.getenv("STRIPE_GOLD_PRICE_ID", "").strip()
STRIPE_DIAMOND_PRICE_ID = os.getenv("STRIPE_DIAMOND_PRICE_ID", "").strip()
STRIPE_MAX_PRICE_ID = os.getenv("STRIPE_MAX_PRICE_ID", "").strip()
STRIPE_BILLING_PORTAL_CONFIGURATION_ID = os.getenv("STRIPE_BILLING_PORTAL_CONFIGURATION_ID", "").strip()
STRIPE_PLAN_PRICE_IDS = {
    "gold": STRIPE_GOLD_PRICE_ID,
    "diamond": STRIPE_DIAMOND_PRICE_ID,
    "max": STRIPE_MAX_PRICE_ID,
}

DISCORD_API = "https://discord.com/api/v10"

# Least-privilege install link for the current AdVance code.
# Required: Create Invite, View Channel, Send Messages, Embed Links and
# Use Application Commands. No Administrator permission is required.
BOT_INVITE_URL = os.getenv(
    "BOT_INVITE_URL",
    "https://discord.com/oauth2/authorize?client_id=1555231607432945806&permissions=2147601409&integration_type=0&scope=bot%20applications.commands",
)

# Cloudflare Turnstile private key: set only in Render environment variables.
TURNSTILE_SECRET_KEY = _env("TURNSTILE_SECRET_KEY")
TURNSTILE_ALLOWED_HOSTNAMES = _env("TURNSTILE_ALLOWED_HOSTNAMES")
# Comma-separated Discord user IDs allowed into the standalone admin dashboard.
ADMIN_DISCORD_IDS = _env("ADMIN_DISCORD_IDS")
