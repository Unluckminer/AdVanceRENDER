# Superseded: AdVance previous database-provider diagnosis (30 October 2026)

This historical report referred to the previous Neon database configuration. It is superseded by `SUPABASE_MIGRATION_GUIDE.md` and `FREE_DATABASE_SETUP.md`. The current application uses `SUPABASE_DB_URL` with the Supabase Session Pooler (port 5432). Do not reuse the former Neon URL or the old Render `DATABASE_URL` environment variable.

The original Render error occurred during `asyncpg.create_pool()` and reported `InsufficientResourcesError: Your account or project has exceeded the quota`. The build itself succeeded.
