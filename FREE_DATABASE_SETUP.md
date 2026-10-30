# AdVance — Supabase database setup and Neon migration

AdVance uses PostgreSQL for persistent user sessions, Discord server setup, subscriptions, campaign cooldowns, placements, reports and uploaded media. Supabase is now the production database provider. The application does not require the Supabase JavaScript/Python SDK: it connects to Supabase's managed PostgreSQL database with `asyncpg`.

## 1. Create the Supabase project

1. Open https://supabase.com/dashboard and create a project.
2. Choose a region close to the Render service where practical.
3. Save the database password securely. Do not put it in GitHub or chat.
4. Open **Connect** in the project dashboard.
5. Select **Session pooler** and copy the connection string on port **5432**. For Render's IPv4 network, this is the recommended connection mode. Do not choose Transaction pooler (port 6543) for the normal AdVance setup.
6. Keep `sslmode=require` in the URI if it is included. The app enforces TLS for Supabase hosts.

The URI normally looks like:

```text
postgresql://postgres.<project-ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require
```

Replace the placeholders with the exact values shown by Supabase. URL-encode special characters in the database password.

## 2. Set Render environment variables

In Render → AdVance web service → Environment:

```text
SUPABASE_DB_URL=<the complete Supabase Session Pooler URL on port 5432>
REQUIRE_PERSISTENT_DATABASE=1
```

Remove the old `DATABASE_URL` variable that pointed at Neon. The new code deliberately ignores the legacy variable so that an old Neon connection cannot accidentally remain active. `render.yaml` declares `SUPABASE_DB_URL` as a secret and sets `REQUIRE_PERSISTENT_DATABASE=1`; this prevents an accidental fallback to temporary SQLite on Render.

Do not add a Supabase `service_role` key for this database connection. It is not required for PostgreSQL access. The database URI is sufficient and must remain private.

## 3. Preserve existing Neon data (recommended before cutover)

A provider change does not automatically copy data. If the existing Neon database contains users, subscriptions, cooldowns, campaigns, reports or image bytes, dump it and restore it into the new Supabase project before deploying the new environment variable.

Install the PostgreSQL command-line tools (`pg_dump`, `pg_restore`, and `psql`) on your Windows PC. In PowerShell, set the two URLs in your local terminal only (do not commit them):

```powershell
$env:OLD_DB_URL = "<existing Neon PostgreSQL connection URL>"
$env:SUPABASE_DB_URL = "<new Supabase Session Pooler URL on port 5432>"

pg_dump --format=custom --no-owner --no-acl --schema=public `
  --file=.\advance-neon.dump $env:OLD_DB_URL

pg_restore --no-owner --no-acl --exit-on-error `
  --dbname=$env:SUPABASE_DB_URL .\advance-neon.dump
```

Run the restore against a new/empty Supabase project before the application has initialized its schema. Do not add `--clean` or `--if-exists`: those flags can drop objects in the target database. PostgreSQL dump/restore includes table data and sequence values; roles and provider-level settings are not copied.

If Neon currently refuses connections because its quota is exhausted, first restore access to the source project or obtain a valid backup. The error in the supplied Render log prevented a connection; it does not prove that the Neon data itself was deleted.

After import, check that the important tables exist and contain rows:

```powershell
psql $env:SUPABASE_DB_URL -c "SELECT 'registered_users' AS table_name, count(*) FROM public.registered_users UNION ALL SELECT 'guilds', count(*) FROM public.guilds UNION ALL SELECT 'subscriptions', count(*) FROM public.subscriptions UNION ALL SELECT 'campaigns', count(*) FROM public.campaigns;"
```

Then set `SUPABASE_DB_URL` in Render and deploy. The service should log:

```text
[AdVance] Database backend: Supabase PostgreSQL (persistent datastore).
```

The `/health` endpoint should report `persistent_database_configured: true`.

## 4. When you are starting with an empty Supabase project

The application creates its tables and applies its additive column migrations during startup. Set the Render environment variables in section 2 and deploy. If this is a truly new database with no previous data, run `/set-up` once in each participating Discord server to save each server's ad channel and role configuration. After that, settings remain in Supabase through Render sleep/wake cycles and redeploys; `/set-up` is not a recurring wake-up step.

## 5. The Free plan's 7-day inactivity pause

Supabase Free projects can be paused when they receive too little database activity over a rolling week. This is not an automatic seven-day deletion or a seven-day data expiry. Supabase says a few genuine database requests per day are usually enough to keep a project active, but it is not a guarantee. Supabase sends warning and pause emails. A paused project keeps its data and settings and can be restored from the dashboard for up to one year after pausing.

AdVance only creates database activity when the bot, website or users actually query/write the database. Render sleeping does not guarantee that the database is active. Do not rely on artificial keep-alive requests as a production availability plan. For a real public launch where users must always be able to log in and use the bot, use Supabase Pro; paid projects are not paused for inactivity.

Supabase Free currently includes 500 MB database quota per project, 1 GB file storage, 5 GB egress and two active free projects. Free projects do not have automatic daily downloadable backups; export the database regularly with `pg_dump` and store that dump somewhere outside the project. Supabase Pro starts at $25/month and includes 8 GB disk and daily backups retained for seven days. Verify current quotas and billing in Supabase before launch.

## 6. Important AdVance storage consideration

The current AdVance implementation stores uploaded ad-image bytes in `uploaded_images` and admin broadcast media bytes in `admin_media_uploads` as PostgreSQL `BYTEA`. Those files count against the database quota, not the separate Supabase Storage quota. A single 8 MB image can consume as much database space as hundreds of small user/server metadata records. Keep this in mind when estimating account capacity. A later scale-up should move image/video blobs into Supabase Storage and keep only object keys/URLs and metadata in PostgreSQL.

## 7. Security checklist

- Never commit `SUPABASE_DB_URL`, Stripe secrets, Discord secrets, session secrets or Turnstile secrets.
- Use the Session Pooler URL (port 5432) from Supabase's Connect panel for the Render backend.
- Keep `REQUIRE_PERSISTENT_DATABASE=1` on Render.
- Keep the database password private and rotate it if it was exposed.
- Retain a separate periodic `pg_dump` backup, especially on Free.
