import asyncio, logging
import stripe
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from typing import Literal
from .. import database as db
from ..config import *
from ..security import current_user

log = logging.getLogger("advance.billing")
router = APIRouter(prefix="/api/billing")
stripe.api_key = STRIPE_SECRET_KEY
PRICE_TO_PLAN = {v: k for k, v in STRIPE_PRICES.items() if v}

def _run(fn, *a, **k): return asyncio.to_thread(lambda: fn(*a, **k))

class Checkout(BaseModel): plan: Literal["gold", "diamond", "max"]

@router.post("/checkout")
async def checkout(b: Checkout, u=Depends(current_user)):
    price = STRIPE_PRICES.get(b.plan)
    if not price: raise HTTPException(503, "stripe_price_not_configured")
    if u["plan"] == b.plan and u["plan_status"] in ("active", "trialing"): raise HTTPException(400, "already_on_plan")
    try:
        cust = u["stripe_customer_id"]
        if not cust:
            cust = (await _run(stripe.Customer.create, metadata={"discord_id": str(u["discord_id"])}, name=u["username"]))["id"]
            await db.pool.execute("UPDATE users SET stripe_customer_id=$2 WHERE discord_id=$1", u["discord_id"], cust)
        if u["stripe_subscription_id"] and u["plan"] != "free":  # Planwechsel mit Proration
            sub = await _run(stripe.Subscription.retrieve, u["stripe_subscription_id"])
            if sub["status"] in ("active", "trialing", "past_due"):
                await _run(stripe.Subscription.modify, sub["id"], items=[{"id": sub["items"]["data"][0]["id"], "price": price}], proration_behavior="create_prorations", cancel_at_period_end=False)
                return {"changed": True}  # Plan wird erst durch den Webhook gesetzt
        s = await _run(stripe.checkout.Session.create, mode="subscription", customer=cust, client_reference_id=str(u["discord_id"]),
                       line_items=[{"price": price, "quantity": 1}], allow_promotion_codes=True,
                       success_url=f"{FRONTEND_URL}/dashboard?checkout=success", cancel_url=f"{FRONTEND_URL}/dashboard?checkout=cancelled")
        return {"url": s["url"]}
    except stripe.StripeError as e:
        log.error("stripe checkout: %s", e); raise HTTPException(502, "stripe_error")

@router.post("/portal")
async def portal(u=Depends(current_user)):
    if not u["stripe_customer_id"]: raise HTTPException(400, "no_stripe_customer")
    kw = {"configuration": STRIPE_PORTAL_CONFIG} if STRIPE_PORTAL_CONFIG else {}
    try:
        s = await _run(stripe.billing_portal.Session.create, customer=u["stripe_customer_id"], return_url=f"{FRONTEND_URL}/dashboard", **kw)
        return {"url": s["url"]}
    except stripe.StripeError as e:
        log.error("stripe portal: %s", e); raise HTTPException(502, "stripe_error")

async def _apply_sub(c, sub):
    cust = sub["customer"]
    item = sub["items"]["data"][0]
    plan = PRICE_TO_PLAN.get(item["price"]["id"])
    status = sub["status"]
    effective = plan if (plan and status in ("active", "trialing", "past_due")) else "free"
    end = sub.get("current_period_end") or item.get("current_period_end")
    await c.execute("""UPDATE users SET plan=$2, plan_status=$3, stripe_subscription_id=$4, cancel_at_period_end=$5,
        plan_period_end=CASE WHEN $6::bigint IS NULL THEN NULL ELSE to_timestamp($6::bigint) END WHERE stripe_customer_id=$1""",
        cust, effective, status, sub["id"], bool(sub.get("cancel_at_period_end")), end)

@router.post("/webhook")
async def webhook(request: Request):
    payload = await request.body()
    try: ev = stripe.Webhook.construct_event(payload, request.headers.get("stripe-signature", ""), STRIPE_WEBHOOK_SECRET)
    except Exception: raise HTTPException(400, "invalid_signature")
    async with db.pool.acquire() as c, c.transaction():
        if not await c.fetchval("INSERT INTO stripe_events(id,type) VALUES($1,$2) ON CONFLICT DO NOTHING RETURNING id", ev["id"], ev["type"]):
            return {"ok": True, "duplicate": True}  # idempotent
        o, t = ev["data"]["object"], ev["type"]
        if t == "checkout.session.completed" and o.get("mode") == "subscription":
            await c.execute("UPDATE users SET stripe_customer_id=$2, stripe_subscription_id=$3 WHERE discord_id=$1", int(o["client_reference_id"]), o["customer"], o["subscription"])
            sub = await _run(stripe.Subscription.retrieve, o["subscription"])
            await _apply_sub(c, sub)
        elif t in ("customer.subscription.created", "customer.subscription.updated"): await _apply_sub(c, o)
        elif t == "customer.subscription.deleted":
            await c.execute("UPDATE users SET plan='free', plan_status='canceled', stripe_subscription_id=NULL, cancel_at_period_end=false, plan_period_end=NULL WHERE stripe_customer_id=$1", o["customer"])
        elif t == "invoice.payment_failed":
            await c.execute("UPDATE users SET plan_status='past_due' WHERE stripe_customer_id=$1", o["customer"])
        await c.execute("INSERT INTO audit_log(actor_id,action,target) VALUES(NULL,$1,$2)", "stripe:" + t, ev["id"])
    return {"ok": True}
