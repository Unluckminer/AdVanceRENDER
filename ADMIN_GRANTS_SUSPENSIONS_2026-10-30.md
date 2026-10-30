# AdVance Admin grants and timed suspensions — 30 October 2026

## Admin dashboard

- Users now have a **Grant plan** action for Gold, Diamond, and MAX.
- A manual grant can last one month, one year, or lifetime. It is persisted in `subscriptions`, marked with `grant_source='admin'`, and receives the tier's Private Ad allowance (Gold: 2; Diamond/MAX: 5).
- Stripe webhook synchronization marks Stripe-managed subscriptions as `grant_source='stripe'` again.
- The user table shows the source and expiry of an active plan.
- The old Ban/Unban UI/API was replaced with Suspend/Unsuspend. The suspension menu provides 1h, 24h, 1m (calendar month), 1y (calendar year), and lifetime.
- Existing browser sessions are invalidated on suspension; OAuth callback, authenticated API access, and campaign operations all enforce it. Expired suspensions are automatically treated as inactive and their stored active flag is cleaned up on access/listing.
- At next login, the user sees a dedicated account-suspended notice with reason and the end date, or lifetime status.
- Existing rows in the legacy `user_bans` database table are preserved. A legacy active row without an expiry is interpreted as a lifetime suspension.

## Supabase migration note (30 October 2026)

The historical Render log showed a database quota failure while connecting to the former Neon PostgreSQL database. The current package replaces that provider configuration with `SUPABASE_DB_URL` and Supabase Session Pooler (port 5432). The old `DATABASE_URL` environment variable is intentionally ignored. Follow `SUPABASE_MIGRATION_GUIDE.md` and `FREE_DATABASE_SETUP.md` to transfer existing rows and set the Render environment.

Render's service root is `server`; `server/.python-version` pins Python 3.12.12. Keep `REQUIRE_PERSISTENT_DATABASE=1` in production so a missing Supabase URL fails visibly instead of silently using ephemeral SQLite.


