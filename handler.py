# handler.py
import json
import hashlib
import hmac
import re
import math
import datetime
import decimal
import statistics
from urllib.parse import urlencode
from typing import Dict, Any, Optional

try:
    import httpx  # optional for live API calls
except ImportError:  # pragma: no cover
    httpx = None  # type: ignore


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _crc16_ccitt(data: bytes, poly: int = 0x1021, init: int = 0xFFFF) -> int:
    """Compute CRC16-CCITT checksum."""
    crc = init
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1) ^ poly if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def _hmac_sha256(key: bytes, msg: bytes) -> str:
    """Return hex HMAC-SHA256."""
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def _validate_payload(action: str, payload: Dict[str, Any]) -> None:
    """Validate required keys for each action."""
    if action == "simulate_reach":
        required = {"post_text", "audience_size", "platform", "hashtag_count", "post_type", "engagement_goal"}
    elif action == "get_daily_report":
        required = {"start_date", "end_date", "metrics"}
    elif action == "upgrade_plan":
        required = {"current_plan", "desired_plan", "currency", "discount_code"}
    else:
        return
    missing = required - payload.keys()
    if missing:
        raise ValueError(f"Missing keys for {action}: {missing}")


def _post_type_multiplier(post_type: str) -> float:
    """Multiplier based on post type."""
    return {"image": 1.0, "video": 1.5, "carousel": 1.2, "text": 0.8}.get(post_type, 1.0)


def _engagement_goal_factor(goal: str) -> float:
    """Factor for engagement goal."""
    return {"likes": 1.0, "comments": 0.7, "shares": 0.5}.get(goal, 1.0)


def _simulate_reach(payload: Dict[str, Any]) -> Dict[str, Any]:
    audience = max(int(payload["audience_size"]), 0)
    hashtags = max(int(payload["hashtag_count"]), 0)
    post_type = payload["post_type"]
    goal = payload["engagement_goal"]

    base = audience * 0.1  # 10% baseline reach
    hashtag_bonus = base * 0.02 * hashtags
    type_bonus = base * (_post_type_multiplier(post_type) - 1)
    goal_bonus = base * (_engagement_goal_factor(goal) - 1)

    predicted_reach = int(base + hashtag_bonus + type_bonus + goal_bonus)
    predicted_engagement = int(predicted_reach * 0.05)  # 5% engagement rate

    return {
        "action": "simulate_reach",
        "predicted_reach": predicted_reach,
        "predicted_engagement": predicted_engagement,
        "breakdown": {
            "base": int(base),
            "hashtag_bonus": int(hashtag_bonus),
            "type_bonus": int(type_bonus),
            "goal_bonus": int(goal_bonus),
        },
        "status": "success",
    }


def _get_daily_report(payload: Dict[str, Any]) -> Dict[str, Any]:
    start = datetime.datetime.fromisoformat(payload["start_date"])
    end = datetime.datetime.fromisoformat(payload["end_date"])
    if start > end:
        raise ValueError("start_date must be <= end_date")
    days = (end - start).days + 1
    metrics = payload["metrics"]

    # Simulate daily data
    data = []
    for i in range(days):
        day = start + datetime.timedelta(days=i)
        reach = math.floor(5000 + 2000 * math.sin(i))
        engagement = math.floor(reach * 0.04)
        data.append({"date": day.date().isoformat(), "reach": reach, "engagement": engagement})

    avg_reach = int(statistics.mean(d["reach"] for d in data))
    avg_engagement = int(statistics.mean(d["engagement"] for d in data))
    return {
        "action": "get_daily_report",
        "start_date": start.date().isoformat(),
        "end_date": end.date().isoformat(),
        "metrics": metrics,
        "average_reach": avg_reach,
        "average_engagement": avg_engagement,
        "daily_data": data,
        "status": "success",
    }


def _upgrade_plan(payload: Dict[str, Any]) -> Dict[str, Any]:
    plan_prices = {"basic": 9.99, "pro": 19.99, "enterprise": 49.99}
    discount_codes = {"save10": 0.10, "half": 0.50}
    currency = payload["currency"]
    current = plan_prices[payload["current_plan"].lower()]
    desired = plan_prices[payload["desired_plan"].lower()]
    discount = discount_codes.get(payload["discount_code"].lower(), 0)

    base = desired - current
    discount_amount = base * discount
    tax_rate = 0.18
    tax = (base - discount_amount) * tax_rate
    final = base - discount_amount + tax

    return {
        "action": "upgrade_plan",
        "current_plan": payload["current_plan"],
        "desired_plan": payload["desired_plan"],
        "base_change": round(base, 2),
        "discount": round(discount_amount, 2),
        "tax": round(tax, 2),
        "final_amount": round(final, 2),
        "currency": currency,
        "status": "success",
    }


# --------------------------------------------------------------------------- #
# Meta API helper (optional)
# --------------------------------------------------------------------------- #
class MetaAPI:
    """Simple wrapper for Meta Graph API calls."""

    def __init__(self, access_token: str):
        self.access_token = access_token
        self.base_url = "https://graph.facebook.com/v18.0"

    def _get(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if httpx is None:  # pragma: no cover
            raise RuntimeError("httpx not installed")
        params = params or {}
        params["access_token"] = self.access_token
        url = f"{self.base_url}/{endpoint}"
        resp = httpx.get(url, params=params, timeout=5)
        resp.raise_for_status()
        return resp.json()

    def get_post_insights(self, post_id: str, metric: str) -> Dict[str, Any]:
        return self._get(f"{post_id}/insights", {"metric": metric})


# --------------------------------------------------------------------------- #
# Main entry points
# --------------------------------------------------------------------------- #
def execute_action(action: str, payload: Dict[str, Any], tenant_ctx: Dict[str, Any]) -> Dict[str, Any]:
    """Dispatch actions and perform domain logic."""
    _validate_payload(action, payload)

    if action == "simulate_reach":
        result = _simulate_reach(payload)
    elif action == "get_daily_report":
        result = _get_daily_report(payload)
    elif action == "upgrade_plan":
        result = _upgrade_plan(payload)
    else:
        result = {"action": action, "status": "unknown_action", "payload": payload}

    # Attach tenant context info
    result["tenant_id"] = tenant_ctx.get("tenant_id")
    result["timestamp"] = datetime.datetime.now(datetime.timezone.utc).isoformat()

    # If access token present, prepare meta sync structure
    if tenant_ctx.get("access_token"):
        result["meta_sync"] = {
            "endpoint": "graph.facebook.com",
            "access_token": tenant_ctx["access_token"][:4] + "****",
        }

    return result


def handle_webhook(event_type: str, payload: Dict[str, Any], tenant_ctx: Dict[str, Any]) -> Dict[str, Any]:
    """Process Meta webhook events."""
    # Verify HMAC signature if provided
    signature = payload.get("signature")
    if signature:
        secret = tenant_ctx.get("webhook_secret", "").encode()
        if secret:
            # Compute signature over payload without the signature field
            payload_copy = {k: v for k, v in payload.items() if k != "signature"}
            msg = json.dumps(payload_copy, separators=(",", ":"), sort_keys=True).encode()
            computed = _hmac_sha256(secret, msg)
            if not hmac.compare_digest(computed, signature):
                return {"handled": False, "error": "invalid_signature"}

    # Map event types to actions
    if event_type in {"invoice.payment_failed", "PAYMENT_OVERDUE"}:
        action = "upgrade_plan"
        plan_payload = {
            "current_plan": "pro",
            "desired_plan": "basic",
            "currency": "USD",
            "discount_code": "",
        }
        result = execute_action(action, plan_payload, tenant_ctx)
    elif event_type in {"orders/paid", "order.created"}:
        action = "simulate_reach"
        reach_payload = {
            "post_text": payload.get("post_text", ""),
            "audience_size": payload.get("audience_size", 50000),
            "platform": payload.get("platform", "instagram"),
            "hashtag_count": payload.get("hashtag_count", 0),
            "post_type": payload.get("post_type", "image"),
            "engagement_goal": payload.get("engagement_goal", "likes"),
        }
        result = execute_action(action, reach_payload, tenant_ctx)
    else:
        result = {"action": "unknown_event", "status": "ignored"}

    return {"handled": True, "event_type": event_type, "result": result}