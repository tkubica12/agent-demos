"""Unit tests for the adc.egress.hook/v1 webhook."""

from __future__ import annotations

from fastapi.testclient import TestClient

from egress_webhook import app as webhook_mod


def test_webhook_returns_transform_decision(monkeypatch):
    monkeypatch.setattr(webhook_mod, "TARGET_SCOPE", "api://test-backend/.default")
    monkeypatch.setattr(
        webhook_mod,
        "_mint_agent_identity_token",
        lambda scope: ("minted-jwt-token", "webhook_broker_uami"),
    )

    client = TestClient(webhook_mod.app)
    response = client.post(
        "/egressWebHook",
        json={
            "apiVersion": "adc.egress.hook/v1",
            "sandboxId": "sbx-12345",
            "request": {
                "protocol": "http",
                "scheme": "https",
                "host": "b2.example.azurecontainerapps.io",
                "path": "/mcp",
                "method": "POST",
                "headers": {"x-agent-profile": "payments"},
            },
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["decision"]["type"] == "Transform"
    headers = {h["name"]: h["value"] for h in body["decision"]["headers"]}
    assert headers["Authorization"] == "Bearer minted-jwt-token"
    assert headers["X-Egress-Hook-Identity"] == "adc.egress.hook/v1:webhook_broker_uami"
    assert headers["X-Hook-Sandbox-Id"] == "sbx-12345"
    assert body["cacheTtlSeconds"] == webhook_mod.CACHE_TTL_SECONDS


def test_webhook_rejects_unknown_contract_version():
    client = TestClient(webhook_mod.app)
    response = client.post(
        "/egressWebHook",
        json={
            "apiVersion": "adc.egress.hook/v99",
            "sandboxId": "sbx-1",
            "request": {"protocol": "http"},
        },
    )
    assert response.status_code == 400
