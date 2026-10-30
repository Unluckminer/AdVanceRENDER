from __future__ import annotations

import asyncio
import hmac
import json
import os
import time
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from nacl.signing import VerifyKey

APP_ID = os.getenv("DISCORD_APPLICATION_ID", "1555231607432945806").strip()
DISCORD_PUBLIC_KEY = os.getenv("DISCORD_PUBLIC_KEY", "").strip()
RENDER_URL = os.getenv("RENDER_URL", "https://advance-iom8.onrender.com").strip().rstrip("/")
RELAY_SECRET = os.getenv("RELAY_SECRET", "").strip()
PORT = int(os.getenv("PORT", "8000"))
# Poll often enough to reduce Render Free cold starts. Interactions also wake Render on demand;
# this helps but cannot guarantee 24/7 uptime if Wispbyte itself is asleep/offline.
KEEPALIVE_MINUTES = max(1, int(os.getenv("KEEPALIVE_MINUTES", "10")))
RENDER_REQUEST_TIMEOUT = float(os.getenv("RENDER_REQUEST_TIMEOUT", "8"))
FORWARD_TIMEOUT_SECONDS = max(10, int(os.getenv("FORWARD_TIMEOUT_SECONDS", "180")))

app = FastAPI(title="AdVance Wispbyte Relay", version="2026.10.11.1")
_pending_modals: dict[str, dict[str, Any]] = {}


def _verify_discord_signature(body: bytes, signature: str, timestamp: str) -> bool:
    if not DISCORD_PUBLIC_KEY or not signature or not timestamp:
        return False
    try:
        message = timestamp.encode("utf-8") + body
        VerifyKey(bytes.fromhex(DISCORD_PUBLIC_KEY)).verify(message, bytes.fromhex(signature))
        return True
    except Exception:
        return False


def _command_parts(payload: dict[str, Any]) -> tuple[str | None, str | None, dict[str, Any] | None]:
    data = payload.get("data") or {}
    root = data.get("name")
    sub_name = None
    sub_option = None
    for option in data.get("options") or []:
        if option.get("type") in (1, 2):  # subcommand / subcommand group
            sub_name = option.get("name")
            sub_option = option
            break
    return root, sub_name, sub_option


def _modal_components(title: str, fields: list[dict[str, Any]], custom_id: str) -> dict[str, Any]:
    rows = []
    for field in fields:
        rows.append({
            "type": 1,
            "components": [{
                "type": 4,
                "custom_id": field["custom_id"],
                "style": field.get("style", 1),
                "label": field["label"],
                "placeholder": field.get("placeholder"),
                "required": field.get("required", True),
                "max_length": field.get("max_length"),
            }]
        })
    return {
        "type": 9,
        "data": {
            "custom_id": custom_id,
            "title": title,
            "components": rows,
        },
    }


def _get_campaign_id_from_edit(data: dict[str, Any]) -> str | None:
    # /ad-edit edit <which>
    for option in data.get("options") or []:
        if option.get("type") == 1 and option.get("name") == "edit":
            for inner in option.get("options") or []:
                if inner.get("name") == "which":
                    return str(inner.get("value"))
    return None


async def _wake_render() -> bool:
    """Wake Render and wait until the HTTP API AND Discord bot are truly ready.

    A 404 is never treated as success: doing so previously allowed the relay to
    forward interactions while the wrong or old endpoint was still answering.
    """
    deadline = time.monotonic() + FORWARD_TIMEOUT_SECONDS
    delay = 1.0
    last_status = "no response"
    async with httpx.AsyncClient(timeout=RENDER_REQUEST_TIMEOUT, follow_redirects=True) as client:
        while time.monotonic() < deadline:
            try:
                response = await client.get(f"{RENDER_URL}/health")
                last_status = f"HTTP {response.status_code}"
                if response.status_code == 200:
                    try:
                        health = response.json()
                    except Exception:
                        health = {}
                    if (health.get("ok") is True and health.get("token_configured") is True
                            and health.get("bot_ready") is True and health.get("client_id_matches_bot") is True):
                        return True
            except Exception as exc:
                last_status = type(exc).__name__
            await asyncio.sleep(delay)
            delay = min(delay * 1.35, 5.0)
    print(f"[AdVance Relay] Render did not become ready within {FORWARD_TIMEOUT_SECONDS}s ({last_status}).")
    return False


async def _forward_to_render(interaction_payload: dict[str, Any], context: dict[str, Any] | None = None) -> bool:
    if not RELAY_SECRET:
        print("[AdVance Relay] RELAY_SECRET is missing; refusing to forward interaction.")
        return False
    ok = await _wake_render()
    if not ok:
        return False
    body = {"interaction": interaction_payload, "context": context or {}}
    headers = {"X-AdVance-Relay-Secret": RELAY_SECRET, "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=RENDER_REQUEST_TIMEOUT, follow_redirects=True) as client:
        delay = 1.0
        deadline = time.monotonic() + FORWARD_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            try:
                response = await client.post(f"{RENDER_URL}/internal/discord/interaction", json=body, headers=headers)
                if response.status_code == 200:
                    try:
                        payload = response.json()
                    except Exception:
                        payload = {}
                    if payload.get("ok") is True and payload.get("accepted") is True:
                        return True
                if 400 <= response.status_code < 500:
                    print(f"[AdVance Relay] Render rejected forwarded interaction (HTTP {response.status_code}): {response.text[:180]}")
                    return False
                print(f"[AdVance Relay] Render interaction endpoint returned HTTP {response.status_code}; retrying.")
            except Exception as exc:
                print(f"[AdVance Relay] Render forward attempt failed: {type(exc).__name__}; retrying.")
            await asyncio.sleep(delay)
            delay = min(delay * 1.35, 5.0)
    return False


async def _send_followup(application_id: str, token: str, *, content: str, ephemeral: bool = True) -> None:
    if not token or not application_id:
        return
    url = f"https://discord.com/api/v10/webhooks/{application_id}/{token}"
    data = {"content": content}
    if ephemeral:
        data["flags"] = 64
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            await client.post(url, json=data)
    except Exception as exc:
        print(f"[AdVance Relay] Discord follow-up failed: {exc}")


async def _cleanup_pending() -> None:
    while True:
        now = time.time()
        for key, value in list(_pending_modals.items()):
            if now - value.get("created", now) > 15 * 60:
                _pending_modals.pop(key, None)
        await asyncio.sleep(60)


async def _keepalive_loop() -> None:
    # Initial wake so the Render service is warm immediately after relay startup.
    await _wake_render()
    while True:
        await asyncio.sleep(KEEPALIVE_MINUTES * 60)
        ok = await _wake_render()
        print(f"[AdVance Relay] Render keepalive: {'OK' if ok else 'FAILED'}")


@app.on_event("startup")
async def startup() -> None:
    asyncio.create_task(_cleanup_pending(), name="relay-cleanup")
    asyncio.create_task(_keepalive_loop(), name="render-keepalive")


@app.get("/")
async def root() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "AdVance Wispbyte Relay",
        "render": RENDER_URL,
        "keepalive_minutes": KEEPALIVE_MINUTES,
    }


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "AdVance Wispbyte Relay",
        "render_url": RENDER_URL,
        "relay_configured": bool(RELAY_SECRET and DISCORD_PUBLIC_KEY),
        "discord_bot_token_used_here": False,
        "version": "2026.10.11.1",
    }


@app.post("/discord/interactions")
async def discord_interactions(request: Request):
    body = await request.body()
    signature = request.headers.get("X-Signature-Ed25519", "")
    timestamp = request.headers.get("X-Signature-Timestamp", "")
    if not _verify_discord_signature(body, signature, timestamp):
        return JSONResponse({"error": "Invalid request signature"}, status_code=401)

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return JSONResponse({"error": "Invalid JSON"}, status_code=400)

    interaction_type = int(payload.get("type", 0))
    if interaction_type == 1:  # Discord endpoint verification ping
        return JSONResponse({"type": 1})

    # Autocomplete must be acknowledged within the same interaction window. We
    # intentionally return an empty list rather than letting a cold Render
    # service time out the autocomplete request.
    if interaction_type == 4:
        return JSONResponse({"type": 8, "data": {"choices": []}})

    root_name, sub_name, _ = _command_parts(payload)

    # Show a clean Discord modal for the three core fields only. Images and all
    # premium creative options are captured in the slash-command bar and retained
    # in the source payload for the Render handler.
    if interaction_type == 2 and root_name == "ad-create":
        command_id = str(payload.get("id") or int(time.time() * 1000))
        custom_id = f"advance:create:{command_id}"
        _pending_modals[custom_id] = {"created": time.time(), "source": payload}
        return JSONResponse(_modal_components(
            "Create an AdVance poster",
            [
                {"custom_id": "headline", "label": "Headline", "placeholder": "Your poster headline", "required": True, "max_length": 80},
                {"custom_id": "text", "label": "Ad text", "placeholder": "Tell people why they should join", "required": True, "max_length": 1000, "style": 2},
                {"custom_id": "reach", "label": "Requested reach", "placeholder": "Example: 250", "required": True, "max_length": 10},
            ],
            custom_id,
        ))

    if interaction_type == 2 and root_name == "ad-edit" and sub_name == "edit":
        campaign_id = _get_campaign_id_from_edit(payload.get("data") or {})
        if not campaign_id:
            return JSONResponse({"type": 5, "data": {"flags": 64}})
        custom_id = f"advance:edit:{campaign_id}:{payload.get('id')}"
        _pending_modals[custom_id] = {"created": time.time(), "campaign_id": campaign_id}
        # Blank-but-clear fields are intentional: the actual current campaign
        # values are read from Render on submit after it wakes up.
        return JSONResponse(_modal_components(
            "Edit AdVance campaign",
            [
                {"custom_id": "headline", "label": "Headline", "placeholder": "New headline", "required": True, "max_length": 80},
                {"custom_id": "text", "label": "Ad text", "placeholder": "New ad text", "required": True, "max_length": 1000, "style": 2},
                {"custom_id": "reach", "label": "Requested reach", "placeholder": "Example: 200", "required": True, "max_length": 8},
                {"custom_id": "badge", "label": "Badge (Gold/Diamond)", "placeholder": "e.g. GAMING • COMMUNITY • EVENT", "required": False, "max_length": 24},
                {"custom_id": "premium_style", "label": "Premium style (optional)", "placeholder": "#635BFF | Join Server | split", "required": False, "max_length": 120},
            ],
            custom_id,
        ))

    if interaction_type == 5:
        custom_id = ((payload.get("data") or {}).get("custom_id") or "")
        pending = _pending_modals.get(custom_id)
        if custom_id.startswith("advance:create:"):
            context = {"mode": "create_submit", "source": (pending or {}).get("source")}
            _pending_modals.pop(custom_id, None)
        elif custom_id.startswith("advance:edit:"):
            context = {"mode": "edit_submit", "campaign_id": (pending or {}).get("campaign_id")}
        else:
            context = {"mode": "modal_submit"}
        # A modal submission must be deferred immediately while Render wakes.
        task = asyncio.create_task(_forward_to_render(payload, context), name="forward-modal-submit")
        async def report_failure():
            ok = await task
            if not ok:
                await _send_followup(APP_ID, str(payload.get("token", "")), content="⚠️ AdVance could not wake the bot backend. Please try again in a few seconds. If this keeps happening, check the Wispbyte relay logs and verify that Discord's Interactions Endpoint points to the Wispbyte `/discord/interactions` URL.")
        asyncio.create_task(report_failure(), name="modal-forward-watch")
        return JSONResponse({"type": 5, "data": {"flags": 64}})

    # Normal command/component interaction: answer immediately with Discord's
    # loading/deferred state, then let Render execute the actual bot logic.
    task = asyncio.create_task(_forward_to_render(payload, {"mode": "normal"}), name="forward-interaction")
    async def report_failure():
        ok = await task
        if not ok:
            await _send_followup(APP_ID, str(payload.get("token", "")), content="⚠️ AdVance could not wake the bot backend. Please try again in a few seconds. If this keeps happening, check the Wispbyte relay logs and verify that Discord's Interactions Endpoint points to the Wispbyte `/discord/interactions` URL.")
    asyncio.create_task(report_failure(), name="interaction-forward-watch")
    return JSONResponse({"type": 5, "data": {"flags": 64}})


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")
