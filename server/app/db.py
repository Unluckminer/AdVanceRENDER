from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import os
import re
import aiosqlite

from .config import DB_PATH

# Supabase is the sole production database provider. The URL is plain PostgreSQL,
# so the rest of the data layer remains provider-agnostic. DATABASE_URL is kept
# as an internal alias because older application modules use this attribute;
# the old Render environment variable named DATABASE_URL is intentionally not
# read, which prevents an old Neon secret from silently being reused.
SUPABASE_DB_URL = os.getenv("SUPABASE_DB_URL", "").strip()
DATABASE_URL = SUPABASE_DB_URL
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]
REQUIRE_PERSISTENT_DATABASE = os.getenv("REQUIRE_PERSISTENT_DATABASE", "0").strip().lower() in {"1", "true", "yes", "on"}
_pool = None

SCHEMA = r"""
            PRAGMA journal_mode=WAL;
            PRAGMA foreign_keys=ON;

            CREATE TABLE IF NOT EXISTS guilds (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                member_count INTEGER NOT NULL DEFAULT 0,
                owner_id TEXT,
                invite_url TEXT,
                ad_channel_id TEXT,
                ad_channel_name TEXT,
                admin_role_id TEXT,
                admin_role_name TEXT,
                enabled INTEGER NOT NULL DEFAULT 0,
                banned INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS campaigns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id TEXT NOT NULL,
                creator_user_id TEXT,
                private_order_id INTEGER,
                kind TEXT NOT NULL DEFAULT 'network',
                plan TEXT NOT NULL DEFAULT 'free',
                badge TEXT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                invite_url TEXT NOT NULL,
                image_url TEXT,
                image_urls TEXT,
                accent_color TEXT NOT NULL DEFAULT '#635BFF',
                button_color TEXT NOT NULL DEFAULT '#635BFF',
                cta_label TEXT NOT NULL DEFAULT 'Join Server',
                ad_layout TEXT NOT NULL DEFAULT 'classic',
                text_scale REAL NOT NULL DEFAULT 1.0,
                bold_words TEXT NOT NULL DEFAULT '[]',
                italic_words TEXT NOT NULL DEFAULT '[]',
                creative_layout TEXT NOT NULL DEFAULT '{}',
                cta_url TEXT,
                visit_server_url TEXT,
                add_friend_url TEXT,
                auto_publish INTEGER NOT NULL DEFAULT 0,
                last_auto_publish_at TEXT,
                last_manual_push_at TEXT,
                requested_reach INTEGER NOT NULL DEFAULT 0,
                price_cents INTEGER NOT NULL DEFAULT 0,
                payment_status TEXT NOT NULL DEFAULT 'not_required',
                status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL,
                started_at TEXT,
                stopped_at TEXT
            );

            CREATE TABLE IF NOT EXISTS placements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_id INTEGER NOT NULL,
                source_guild_id TEXT NOT NULL,
                target_guild_id TEXT NOT NULL,
                message_id TEXT NOT NULL,
                target_channel_id TEXT NOT NULL,
                target_channel_name TEXT,
                target_audience INTEGER NOT NULL DEFAULT 0,
                combined_audience INTEGER NOT NULL DEFAULT 0,
                clicks INTEGER NOT NULL DEFAULT 0,
                posted_at TEXT NOT NULL,
                removed_at TEXT,
                FOREIGN KEY(campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                discord_user_id TEXT NOT NULL,
                username TEXT NOT NULL,
                avatar TEXT,
                expires_at TEXT NOT NULL,
                guild_ids TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS registered_users (
                discord_user_id TEXT PRIMARY KEY,
                email TEXT,
                email_verified INTEGER NOT NULL DEFAULT 0,
                username TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS oauth_states (
                state TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                redirect_after TEXT NOT NULL DEFAULT '/'
            );

            CREATE TABLE IF NOT EXISTS login_tickets (
                ticket TEXT PRIMARY KEY,
                session_token TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS subscriptions (
                discord_user_id TEXT PRIMARY KEY,
                plan TEXT NOT NULL DEFAULT 'free',
                status TEXT NOT NULL DEFAULT 'inactive',
                stripe_customer_id TEXT,
                stripe_subscription_id TEXT,
                current_period_end TEXT,
                grant_source TEXT NOT NULL DEFAULT 'stripe',
                private_ads_allowance INTEGER NOT NULL DEFAULT 0,
                private_ads_used INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS private_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                discord_user_id TEXT NOT NULL,
                guild_id TEXT NOT NULL,
                campaign_id INTEGER,
                requested_reach INTEGER NOT NULL,
                amount_cents INTEGER NOT NULL,
                currency TEXT NOT NULL DEFAULT 'eur',
                status TEXT NOT NULL DEFAULT 'pending',
                stripe_session_id TEXT UNIQUE,
                plan TEXT NOT NULL DEFAULT 'free',
                image_urls TEXT,
                accent_color TEXT,
                button_color TEXT NOT NULL DEFAULT '#635BFF',
                cta_label TEXT,
                cta_url TEXT,
                visit_server_url TEXT,
                add_friend_url TEXT,
                auto_publish INTEGER NOT NULL DEFAULT 0,
                ad_layout TEXT,
                text_scale REAL NOT NULL DEFAULT 1.0,
                bold_words TEXT NOT NULL DEFAULT '[]',
                italic_words TEXT NOT NULL DEFAULT '[]',
                creative_layout TEXT NOT NULL DEFAULT '{}',
                server_invite_url TEXT,
                badge TEXT,
                title TEXT,
                description TEXT,
                created_at TEXT NOT NULL,
                paid_at TEXT
            );

            CREATE TABLE IF NOT EXISTS stripe_checkout_failures (
                checkout_session_id TEXT PRIMARY KEY,
                discord_user_id TEXT NOT NULL,
                checkout_mode TEXT NOT NULL,
                event_type TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS push_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                campaign_id INTEGER NOT NULL,
                source_guild_id TEXT NOT NULL,
                creator_user_id TEXT NOT NULL,
                push_type TEXT NOT NULL DEFAULT 'manual',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                placement_id INTEGER NOT NULL,
                reporter_id TEXT NOT NULL,
                reason TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                reviewed_by TEXT,
                reviewed_at TEXT,
                UNIQUE(placement_id, reporter_id)
            );

            CREATE TABLE IF NOT EXISTS uploaded_images (
                filename TEXT PRIMARY KEY,
                content_type TEXT NOT NULL,
                content BYTEA NOT NULL,
                created_at TEXT NOT NULL,
                retention_reason TEXT NOT NULL DEFAULT 'temporary',
                expires_at TEXT
            );

            CREATE TABLE IF NOT EXISTS user_bans (
                discord_user_id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                reason TEXT NOT NULL,
                banned_by TEXT NOT NULL,
                banned_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                expires_at TEXT
            );

            CREATE TABLE IF NOT EXISTS admin_media_uploads (
                filename TEXT PRIMARY KEY,
                original_name TEXT NOT NULL,
                content_type TEXT NOT NULL,
                content BYTEA NOT NULL,
                size_bytes INTEGER NOT NULL,
                uploaded_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS admin_broadcasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                media_filename TEXT,
                cta_label TEXT,
                cta_url TEXT,
                author_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                target_count INTEGER NOT NULL DEFAULT 0,
                success_count INTEGER NOT NULL DEFAULT 0,
                failure_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT
            );

            CREATE TABLE IF NOT EXISTS admin_broadcast_deliveries (
                broadcast_id INTEGER NOT NULL,
                guild_id TEXT NOT NULL,
                guild_name TEXT NOT NULL,
                channel_id TEXT,
                message_id TEXT,
                status TEXT NOT NULL,
                error TEXT,
                delivered_at TEXT,
                PRIMARY KEY (broadcast_id, guild_id)
            );
            """
MIGRATIONS = [
    ("oauth_states", "redirect_after", "TEXT NOT NULL DEFAULT '/'"),
    ("guilds", "admin_role_id", "TEXT"),
    ("guilds", "admin_role_name", "TEXT"),
    ("campaigns", "creator_user_id", "TEXT"),
    ("campaigns", "private_order_id", "INTEGER"),
    ("campaigns", "kind", "TEXT NOT NULL DEFAULT 'network'"),
    ("campaigns", "plan", "TEXT NOT NULL DEFAULT 'free'"),
    ("campaigns", "badge", "TEXT"),
    ("campaigns", "requested_reach", "INTEGER NOT NULL DEFAULT 0"),
    ("campaigns", "price_cents", "INTEGER NOT NULL DEFAULT 0"),
    ("campaigns", "payment_status", "TEXT NOT NULL DEFAULT 'not_required'"),
    ("campaigns", "image_urls", "TEXT"),
    ("campaigns", "accent_color", "TEXT NOT NULL DEFAULT '#635BFF'"),
    ("campaigns", "button_color", "TEXT NOT NULL DEFAULT '#635BFF'"),
    ("campaigns", "cta_label", "TEXT NOT NULL DEFAULT 'Join Server'"),
    ("campaigns", "ad_layout", "TEXT NOT NULL DEFAULT 'classic'"),
    ("campaigns", "text_scale", "REAL NOT NULL DEFAULT 1.0"),
    ("campaigns", "bold_words", "TEXT NOT NULL DEFAULT '[]'"),
    ("campaigns", "italic_words", "TEXT NOT NULL DEFAULT '[]'"),
    ("campaigns", "creative_layout", "TEXT NOT NULL DEFAULT '{}'"),
    ("campaigns", "cta_url", "TEXT"),
    ("campaigns", "visit_server_url", "TEXT"),
    ("campaigns", "add_friend_url", "TEXT"),
    ("campaigns", "auto_publish", "INTEGER NOT NULL DEFAULT 0"),
    ("campaigns", "last_auto_publish_at", "TEXT"),
    ("campaigns", "last_manual_push_at", "TEXT"),
    ("placements", "removed_at", "TEXT"),
    ("private_orders", "plan", "TEXT NOT NULL DEFAULT 'free'"),
    ("private_orders", "image_urls", "TEXT"),
    ("private_orders", "accent_color", "TEXT"),
    ("private_orders", "button_color", "TEXT NOT NULL DEFAULT '#635BFF'"),
    ("private_orders", "cta_label", "TEXT"),
    ("private_orders", "cta_url", "TEXT"),
    ("private_orders", "visit_server_url", "TEXT"),
    ("private_orders", "add_friend_url", "TEXT"),
    ("private_orders", "auto_publish", "INTEGER NOT NULL DEFAULT 0"),
    ("private_orders", "ad_layout", "TEXT"),
    ("private_orders", "text_scale", "REAL NOT NULL DEFAULT 1.0"),
    ("private_orders", "bold_words", "TEXT NOT NULL DEFAULT '[]'"),
    ("private_orders", "italic_words", "TEXT NOT NULL DEFAULT '[]'"),
    ("private_orders", "creative_layout", "TEXT NOT NULL DEFAULT '{}'"),
    ("private_orders", "server_invite_url", "TEXT"),
    ("private_orders", "badge", "TEXT"),
    ("private_orders", "title", "TEXT"),
    ("private_orders", "description", "TEXT"),
    ("reports", "status", "TEXT NOT NULL DEFAULT 'open'"),
    ("reports", "reviewed_by", "TEXT"),
    ("reports", "reviewed_at", "TEXT"),
    ("user_bans", "expires_at", "TEXT"),
    ("subscriptions", "grant_source", "TEXT NOT NULL DEFAULT 'stripe'"),
    ("uploaded_images", "retention_reason", "TEXT NOT NULL DEFAULT 'temporary'"),
    ("uploaded_images", "expires_at", "TEXT"),
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pg_placeholders(query: str) -> str:
    """Translate SQLite question-mark placeholders into PostgreSQL $n placeholders."""
    index = 0
    out = []
    in_single = False
    in_double = False
    i = 0
    while i < len(query):
        ch = query[i]
        if ch == "'" and not in_double:
            # SQL escapes a quote by doubling it.
            if in_single and i + 1 < len(query) and query[i + 1] == "'":
                out.extend(["'", "'"]); i += 2; continue
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        if ch == "?" and not in_single and not in_double:
            index += 1
            out.append(f"${index}")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


async def init_db() -> None:
    global _pool
    if not DATABASE_URL and REQUIRE_PERSISTENT_DATABASE:
        raise RuntimeError(
            "SUPABASE_DB_URL is missing. Configure the Supabase Session Pooler "
            "connection string in Render Environment; refusing to start with "
            "ephemeral SQLite because production sessions, plans and cooldowns "
            "must persist across restarts."
        )
    if DATABASE_URL:
        try:
            import asyncpg
        except ImportError as exc:
            raise RuntimeError("SUPABASE_DB_URL is set but asyncpg is not installed. Add asyncpg to server/requirements.txt.") from exc
        # Render/hosted PostgreSQL URLs often use libpq's sslmode=require query
        # parameter. asyncpg takes TLS as a Python argument instead, so translate it.
        parsed = urlsplit(DATABASE_URL)
        query_items = parse_qsl(parsed.query, keep_blank_values=True)
        sslmode = next((v.lower() for k, v in query_items if k.lower() == "sslmode"), "")
        clean_query = urlencode([(k, v) for k, v in query_items if k.lower() != "sslmode"])
        dsn = urlunsplit((parsed.scheme, parsed.netloc, parsed.path, clean_query, parsed.fragment))
        hostname = (parsed.hostname or "").lower()
        is_supabase = hostname.endswith(".supabase.co") or hostname.endswith(".pooler.supabase.com")
        # Supabase requires TLS. Session pooler (port 5432) is the recommended
        # choice for this always-on Render backend on IPv4-only outbound networks.
        ssl = "require" if is_supabase or sslmode in {"require", "verify-ca", "verify-full"} else None
        connect_options = {}
        # Transaction pooler (port 6543) does not support prepared statements.
        # Session mode (5432) remains preferred, but avoid asyncpg statement
        # caching if an operator explicitly configures transaction mode.
        if parsed.port == 6543:
            connect_options["statement_cache_size"] = 0
        _pool = await asyncpg.create_pool(
            dsn, ssl=ssl, min_size=1, max_size=3, command_timeout=30, **connect_options
        )
        pg_schema = SCHEMA.replace("PRAGMA journal_mode=WAL;", "").replace("PRAGMA foreign_keys=ON;", "")
        pg_schema = pg_schema.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
        for statement in pg_schema.split(";"):
            statement = statement.strip()
            if statement:
                await _pool.execute(statement)
        for table, column, definition in MIGRATIONS:
            try:
                await _pool.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            except Exception:
                # Column already exists on an established schema; other schema
                # problems surface when the app tries to use the column.
                pass
        await _pool.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_campaigns_private_order_id ON campaigns(private_order_id)")
        await _pool.execute("CREATE INDEX IF NOT EXISTS idx_reports_status_created ON reports(status, created_at)")
        print("[AdVance] Database backend: Supabase PostgreSQL (persistent datastore).")
        return

    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(SCHEMA)
        await db.commit()
        for table, column, definition in MIGRATIONS:
            try:
                await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
            except Exception:
                pass
        await db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_campaigns_private_order_id ON campaigns(private_order_id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_reports_status_created ON reports(status, created_at)")
        await db.commit()
    print(f"[AdVance] Database backend: SQLite at {DB_PATH}. This is for local development only; configure SUPABASE_DB_URL for persistent Render production data.")


async def close_db() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


async def execute(query: str, params=(), *, fetch: bool = False, fetchall: bool = False):
    if _pool is not None:
        pg_query = _pg_placeholders(query)
        if fetch:
            row = await _pool.fetchrow(pg_query, *params)
            return dict(row) if row else None
        if fetchall:
            rows = await _pool.fetch(pg_query, *params)
            return [dict(row) for row in rows]
        match = re.match(r"\s*INSERT\s+INTO\s+([a-z_]+)", query, re.IGNORECASE)
        id_tables = {"campaigns", "placements", "private_orders", "reports", "admin_broadcasts"}
        if match and match.group(1).lower() in id_tables and "RETURNING" not in query.upper():
            row = await _pool.fetchrow(pg_query.rstrip().rstrip(";") + " RETURNING id", *params)
            return row["id"] if row else None
        await _pool.execute(pg_query, *params)
        return None

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA foreign_keys=ON")
        cur = await db.execute(query, params)
        await db.commit()
        if fetch:
            row = await cur.fetchone()
            return dict(row) if row else None
        if fetchall:
            rows = await cur.fetchall()
            return [dict(row) for row in rows]
        return cur.lastrowid
