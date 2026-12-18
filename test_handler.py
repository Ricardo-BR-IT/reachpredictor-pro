import pytest
from handler import execute_action, handle_webhook


def test_simulate_reach_default_payload():
    payload = {
        "post_text": "Just launched our new product!",
        "audience_size": 50000,
        "platform": "instagram",
        "hashtag_count": 5,
        "post_type": "image",
        "engagement_goal": "likes",
    }
    tenant_ctx = {"tenant_id": "t1"}
    result = execute_action("simulate_reach", payload, tenant_ctx)

    assert result["action"] == "simulate_reach"
    assert result["status"] == "success"
    assert result["tenant_id"] == "t1"
    assert "timestamp" in result

    # base = 50000 * 0.1 = 5000
    # hashtag_bonus = 5000 * 0.02 * 5 = 500
    # type_bonus = 5000 * (1.0 - 1) = 0
    # goal_bonus = 5000 * (1.0 - 1) = 0
    # predicted_reach = 5000 + 500 + 0 + 0 = 5500
    # predicted_engagement = int(5500 * 0.05) = 275
    assert result["predicted_reach"] == 5500
    assert result["predicted_engagement"] == 275
    assert result["breakdown"]["base"] == 5000
    assert result["breakdown"]["hashtag_bonus"] == 500
    assert result["breakdown"]["type_bonus"] == 0
    assert result["breakdown"]["goal_bonus"] == 0


def test_upgrade_plan_and_daily_report_edge_cases():
    # Test upgrade_plan with discount
    upgrade_payload = {
        "current_plan": "basic",
        "desired_plan": "pro",
        "currency": "EUR",
        "discount_code": "save10",
    }
    tenant_ctx = {"tenant_id": "t2"}
    result = execute_action("upgrade_plan", upgrade_payload, tenant_ctx)

    assert result["action"] == "upgrade_plan"
    assert result["status"] == "success"
    assert result["currency"] == "EUR"
    # base = 19.99 - 9.99 = 10.00
    # discount = 10.00 * 0.10 = 1.00
    # tax = (10.00 - 1.00) * 0.18 = 1.62
    # final = 10.00 - 1.00 + 1.62 = 10.62
    assert result["base_change"] == 10.00
    assert result["discount"] == 1.00
    assert result["tax"] == 1.62
    assert result["final_amount"] == 10.62

    # Test get_daily_report with single day
    report_payload = {
        "start_date": "2024-01-01T00:00:00",
        "end_date": "2024-01-01T00:00:00",
        "metrics": ["reach", "engagement"],
    }
    result2 = execute_action("get_daily_report", report_payload, tenant_ctx)
    assert result2["action"] == "get_daily_report"
    assert result2["status"] == "success"
    assert len(result2["daily_data"]) == 1
    assert result2["start_date"] == "2024-01-01"
    assert result2["end_date"] == "2024-01-01"


def test_handle_webhook_payment_event():
    payload = {
        "post_text": "Test post",
        "audience_size": 10000,
        "platform": "facebook",
        "hashtag_count": 2,
        "post_type": "video",
        "engagement_goal": "comments",
    }
    tenant_ctx = {"tenant_id": "t3", "webhook_secret": "secret123"}
    result = handle_webhook("orders/paid", payload, tenant_ctx)

    assert result["handled"] is True
    assert result["event_type"] == "orders/paid"
    assert result["result"]["action"] == "simulate_reach"
    assert result["result"]["status"] == "success"
    assert result["result"]["tenant_id"] == "t3"


def test_boundary_and_invalid_values():
    # Test zero audience size
    zero_payload = {
        "post_text": "Test",
        "audience_size": 0,
        "platform": "instagram",
        "hashtag_count": 0,
        "post_type": "text",
        "engagement_goal": "shares",
    }
    tenant_ctx = {"tenant_id": "t4"}
    result = execute_action("simulate_reach", zero_payload, tenant_ctx)
    assert result["predicted_reach"] == 0
    assert result["predicted_engagement"] == 0

    # Test missing required keys
    with pytest.raises(ValueError, match="Missing keys"):
        execute_action("simulate_reach", {"post_text": "incomplete"}, tenant_ctx)

    # Test invalid date range
    invalid_date_payload = {
        "start_date": "2024-01-10T00:00:00",
        "end_date": "2024-01-01T00:00:00",
        "metrics": ["reach"],
    }
    with pytest.raises(ValueError, match="start_date must be <= end_date"):
        execute_action("get_daily_report", invalid_date_payload, tenant_ctx)

    # Test unknown action
    unknown_result = execute_action("unknown_action", {}, tenant_ctx)
    assert unknown_result["status"] == "unknown_action"

    # Test webhook with invalid signature
    import json
    import hmac
    import hashlib

    webhook_payload = {"data": "test", "signature": "invalid_sig"}
    tenant_ctx2 = {"tenant_id": "t5", "webhook_secret": "mysecret"}
    result = handle_webhook("orders/paid", webhook_payload, tenant_ctx2)
    assert result["handled"] is False
    assert result["error"] == "invalid_signature"