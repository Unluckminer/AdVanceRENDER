# Wispbyte relay setup for this Render project

Wispbyte is a relay-only service. It does not run the Discord bot and never needs `DISCORD_BOT_TOKEN`.

## Start command

`python -m pip install --user -r requirements.txt && python -m uvicorn run:app --host 0.0.0.0 --port $PORT`

Upload/extract only the contents of `AdVance_WISPBYTE_RELAY_WAKEUP_2026-10-09.zip` into the Wispbyte app root. Its root must contain `run.py` and `requirements.txt`. Calling Uvicorn as `python -m uvicorn` avoids the `uvicorn: command not found` failure when pip installs to `~/.local/bin` outside the shell's `PATH`.

## Wispbyte environment variables

- `DISCORD_APPLICATION_ID=1555231607432945806`
- `DISCORD_PUBLIC_KEY=<Developer Portal → General Information → Public Key>`
- `RENDER_URL=https://advance-iom8.onrender.com`
- `RELAY_SECRET=<long random secret>`
- `KEEPALIVE_MINUTES=10`
- `FORWARD_TIMEOUT_SECONDS=90`
- `RENDER_REQUEST_TIMEOUT=8`

Set Render's `WISPBYTE_RELAY_SECRET` to the **exact same value** as Wispbyte's `RELAY_SECRET`.

## Discord endpoint

Discord Developer Portal → General Information → Interactions Endpoint URL:

`https://<YOUR-WISPBYTE-PUBLIC-HOST>/discord/interactions`

Do **not** point this at Render directly. Wispbyte acknowledges the interaction immediately, wakes Render, waits for `/health` to confirm that the bot is ready, then forwards the interaction.

`<YOUR-WISPBYTE-PUBLIC-HOST>` must be replaced with the real public HTTPS hostname assigned to this running Wispbyte service. The base domain alone is insufficient: `/discord/interactions` is required. Discord verifies the endpoint by POSTing a signed ping request, so Wispbyte must be running and have the correct `DISCORD_PUBLIC_KEY` before you save the endpoint.

For persistent setup/configuration when Render Free sleeps, configure `SUPABASE_DB_URL` on Render to a durable PostgreSQL database. Once per server, run `/set-up` after the first database switch; subsequent wake-ups should reuse the saved configuration.
