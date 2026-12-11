CREATE TABLE IF NOT EXISTS users (
  discord_id bigint PRIMARY KEY, username text NOT NULL, avatar text,
  plan text NOT NULL DEFAULT 'free' CHECK (plan IN ('free','gold','diamond','max')),
  plan_status text NOT NULL DEFAULT 'active',
  stripe_customer_id text UNIQUE, stripe_subscription_id text,
  plan_period_end timestamptz, cancel_at_period_end boolean NOT NULL DEFAULT false,
  banned boolean NOT NULL DEFAULT false, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS sessions (
  token_hash text PRIMARY KEY, user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  csrf text NOT NULL, expires_at timestamptz NOT NULL,
  last_seen timestamptz NOT NULL DEFAULT now(), created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS sessions_seen ON sessions(last_seen);
CREATE TABLE IF NOT EXISTS guilds (
  guild_id bigint PRIMARY KEY, name text NOT NULL DEFAULT '', member_count int NOT NULL DEFAULT 0,
  ad_channel_id bigint, admin_role_id bigint, bot_present boolean NOT NULL DEFAULT true,
  enabled boolean NOT NULL DEFAULT false, problems text[] NOT NULL DEFAULT '{}',
  banned boolean NOT NULL DEFAULT false, last_scan timestamptz, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS user_guilds (
  user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE, guild_id bigint NOT NULL,
  can_manage boolean NOT NULL DEFAULT false, PRIMARY KEY (user_id, guild_id));
CREATE TABLE IF NOT EXISTS ads (
  id bigserial PRIMARY KEY, owner_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  guild_id bigint REFERENCES guilds ON DELETE SET NULL,
  headline text NOT NULL, description text NOT NULL DEFAULT '', badge text,
  images jsonb NOT NULL DEFAULT '[]', button_label text, button_url text,
  button_color text NOT NULL DEFAULT 'blurple', text_size text NOT NULL DEFAULT 'normal',
  layout jsonb, is_private boolean NOT NULL DEFAULT false,
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','paused','removed')),
  last_pushed_at timestamptz, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS ads_owner ON ads(owner_id, status);
CREATE TABLE IF NOT EXISTS push_log (
  id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  ad_id bigint NOT NULL REFERENCES ads ON DELETE CASCADE, source text NOT NULL DEFAULT 'manual',
  created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS push_user_time ON push_log(user_id, created_at DESC);
CREATE TABLE IF NOT EXISTS publications (
  id bigserial PRIMARY KEY, ad_id bigint NOT NULL REFERENCES ads ON DELETE CASCADE,
  push_id bigint NOT NULL REFERENCES push_log ON DELETE CASCADE, target_guild_id bigint NOT NULL,
  channel_id bigint, message_id bigint, status text NOT NULL CHECK (status IN ('sent','failed')),
  error text, reach int NOT NULL DEFAULT 0, created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (push_id, target_guild_id));
CREATE INDEX IF NOT EXISTS pub_target_time ON publications(target_guild_id, created_at DESC);
CREATE INDEX IF NOT EXISTS pub_ad ON publications(ad_id);
CREATE TABLE IF NOT EXISTS jobs (
  id bigserial PRIMARY KEY, kind text NOT NULL, payload jsonb NOT NULL DEFAULT '{}',
  status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed')),
  run_at timestamptz NOT NULL DEFAULT now(), attempts int NOT NULL DEFAULT 0,
  last_error text, locked_at timestamptz, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS jobs_due ON jobs(status, run_at);
CREATE TABLE IF NOT EXISTS autopublish (
  id bigserial PRIMARY KEY, user_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  ad_id bigint NOT NULL UNIQUE REFERENCES ads ON DELETE CASCADE, interval_minutes int NOT NULL,
  next_run timestamptz NOT NULL DEFAULT now(), active boolean NOT NULL DEFAULT true,
  last_run timestamptz, last_error text);
CREATE INDEX IF NOT EXISTS autopublish_due ON autopublish(active, next_run);
CREATE TABLE IF NOT EXISTS reports (
  id bigserial PRIMARY KEY, ad_id bigint REFERENCES ads ON DELETE SET NULL,
  reporter_discord_id bigint NOT NULL, origin_guild_id bigint, target_guild_id bigint, channel_id bigint,
  reason text NOT NULL, details text, status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
  resolution text, closed_by bigint, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS reports_status ON reports(status, created_at DESC);
CREATE TABLE IF NOT EXISTS audit_log (
  id bigserial PRIMARY KEY, actor_id bigint, action text NOT NULL, target text,
  meta jsonb, created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS stripe_events (id text PRIMARY KEY, type text NOT NULL, received_at timestamptz NOT NULL DEFAULT now());
