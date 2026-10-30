# AdVance — Supabase migration quick guide

This project has moved its production database setting from the old Neon `DATABASE_URL` to `SUPABASE_DB_URL`. The application uses standard PostgreSQL via `asyncpg`; no Supabase SDK is required for the database connection.

## Render environment

Set:

```text
SUPABASE_DB_URL=<Supabase Session Pooler URL on port 5432>
REQUIRE_PERSISTENT_DATABASE=1
```

Remove the old Render `DATABASE_URL` secret. The app deliberately ignores that legacy variable and fails startup if the required Supabase URL is missing. Use **Supabase Dashboard → Connect → Session pooler**, not Transaction pooler, for the always-running Render service. The Session Pooler is IPv4-compatible and uses port 5432. Keep TLS enabled (`sslmode=require`).

## Migrate existing Neon data

A provider switch does not copy the old data automatically. With both databases reachable, run from PowerShell after installing PostgreSQL client tools:

```powershell
$env:OLD_DB_URL = "<old PostgreSQL connection URL>"
$env:SUPABASE_DB_URL = "<new Supabase Session Pooler URL>"

pg_dump --format=custom --no-owner --no-acl --schema=public --file=.\advance-neon.dump $env:OLD_DB_URL
pg_restore --no-owner --no-acl --exit-on-error --dbname=$env:SUPABASE_DB_URL .\advance-neon.dump
```

Restore into a fresh Supabase project before the app has created its schema. Do not use `--clean` on the target. Check `registered_users`, `guilds`, `subscriptions` and `campaigns` row counts before switching Render. If the old Neon project is still blocked by its quota, reconnect/restore it or obtain an existing dump first; the database provider switch itself cannot recover data from an inaccessible source.

Detailed steps, the Free plan's 7-day inactivity pause and storage considerations are in [FREE_DATABASE_SETUP.md](FREE_DATABASE_SETUP.md).


## Ad image retention (2026-10-30)

Ordinary network-ad image uploads are written to a temporary local upload directory and sent to Discord as message attachments. After the first successful publish, AdVance rewrites campaign image references to the Discord CDN attachment URLs and deletes its own temporary copies. Manual republishing uses these Discord-hosted attachments.

Only MAX campaigns with AutoPublish enabled retain source image BLOBs in `uploaded_images`; these are promoted to permanent retention after a successful first publish and deleted when the campaign is stopped/deleted. Private Ad checkout images are kept temporarily for up to seven days so paid Stripe orders can recover after a bot restart, then removed after fulfillment or expiry.

The Ads page now supports permanent deletion. It removes Discord placements, reports, push history, campaign rows and any AdVance-owned upload bytes. Completed Private Ad payment rows are retained only as a billing audit record; creative content and image references are redacted.
