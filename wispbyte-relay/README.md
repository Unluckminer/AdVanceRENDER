# AdVance Wispbyte Relay

This is the **relay only**. It receives signed Discord interactions, acknowledges `/ad-create` with a native modal immediately, wakes Render, then forwards the modal submission and original image attachments to the real bot.

## Important

- Wispbyte does **not** run the Discord bot.
- Wispbyte does **not** need `DISCORD_BOT_TOKEN`.
- The Discord bot token stays on Render only.
- Upload only this folder's contents to Wispbyte—not the whole Render project.

## Environment variables

- `DISCORD_APPLICATION_ID=1555231607432945806`
- `DISCORD_PUBLIC_KEY=<Public Key from Discord Developer Portal → General Information>`
- `RENDER_URL=https://advance-iom8.onrender.com`
- `RELAY_SECRET=<same long random secret as Render WISPBYTE_RELAY_SECRET>`
- `KEEPALIVE_MINUTES=10`
- `RENDER_REQUEST_TIMEOUT=8`
- `FORWARD_TIMEOUT_SECONDS=180`

## Wispbyte Startup Command

Use this exact single command in the Startup Command field:

```bash
python -m pip install --user -r requirements.txt && python -m uvicorn run:app --host 0.0.0.0 --port $PORT
```

Using `python -m uvicorn` avoids the `uvicorn: command not found` issue where Wispbyte installs scripts into a user-local directory not on PATH.

## Discord Interactions Endpoint URL

In Discord Developer Portal → General Information, set **Interactions Endpoint URL** to the exact public HTTPS host Wispbyte assigns to this relay, plus `/discord/interactions`:

`https://YOUR-ACTUAL-WISPBYTE-HOST/discord/interactions`

Do not type the placeholder literally, and do not use the website URL or Render URL here. The relay must be running and `DISCORD_PUBLIC_KEY` must exactly match the application's Public Key for Discord to verify the endpoint. The relay's HTTP `POST /discord/interactions` route handles Discord's verification ping.

## Ad creation behavior

- `/ad-create` opens a real Discord modal for headline, text, requested reach, badge, and premium styling.
- Attach images through the command's `image1`–`image5` attachment fields before submitting; Discord modals themselves cannot accept attachments.
- Premium styling format: `#635BFF | Join Server | split | 1.2 | events, giveaways` (accent, CTA label, layout, text scale, bold words).
- Standard buttons are free. Custom CTA text, custom text size, and bold-word styling require Diamond.

## Wake-up behavior

The relay checks Render `/health` until the API and Discord bot are ready, then forwards the interaction (up to 180 seconds by default). Keepalive traffic every 10 minutes can reduce cold starts, but it is not a 24/7 guarantee if Wispbyte itself is offline or asleep.

`GET /health` shows whether the relay is configured. `GET /` is a simple health page. The relay never needs or prints a bot token.
