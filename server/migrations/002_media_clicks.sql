CREATE TABLE IF NOT EXISTS media (
  id bigserial PRIMARY KEY, owner_id bigint NOT NULL REFERENCES users ON DELETE CASCADE,
  path text NOT NULL UNIQUE, url text NOT NULL, size int NOT NULL, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS media_owner ON media(owner_id);
CREATE TABLE IF NOT EXISTS ad_clicks (
  id bigserial PRIMARY KEY, ad_id bigint NOT NULL REFERENCES ads ON DELETE CASCADE,
  clicker_id bigint NOT NULL, guild_id bigint, created_at timestamptz NOT NULL DEFAULT now());
CREATE INDEX IF NOT EXISTS clicks_ad ON ad_clicks(ad_id);
