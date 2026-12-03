"""Lightweight ACA Sandbox Egress Webhook implementing adc.egress.hook/v1.

Demonstrates externalizing multi-step token exchange (e.g., Agent Identity / Agent User FIC,
or a dedicated broker UAMI) outside the Hermes microVM via `hookRef` in ACA Sandbox Egress Policy.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx
import jwt
from azure.identity import DefaultAzureCredential
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, Field
import uvicorn

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("mcplab.egress_webhook")

TENANT_ID = os.getenv("AZURE_TENANT_ID", "").strip()
TARGET_SCOPE = os.getenv("HOOK_TARGET_SCOPE", "").strip()
WEBHOOK_UAMI_CLIENT_ID = os.getenv("HOOK_UAMI_CLIENT_ID", "").strip() or None
AGENT_BLUEPRINT_CLIENT_ID = os.getenv("AGENT_BLUEPRINT_CLIENT_ID", "").strip()
AGENT_IDENTITY_CLIENT_ID = os.getenv("AGENT_IDENTITY_CLIENT_ID", "").strip()
CACHE_TTL_SECONDS = int(os.getenv("HOOK_CACHE_TTL_SECONDS", "60"))

_credential = DefaultAzureCredential(managed_identity_client_id=WEBHOOK_UAMI_CLIENT_ID)


class HookRequestInfo(BaseModel):
    protocol: str = "http"
    scheme: str | None = "https"
    host: str | None = None
    path: str | None = None
    method: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)


class EgressHookPayload(BaseModel):
    apiVersion: str
    sandboxId: str
    armSandboxGroupResourceId: str | None = None
    request: HookRequestInfo


def _mint_agent_identity_token(target_scope: str) -> tuple[str, str]:
    """Acquire an outbound Entra token using either optional Agent Identity FIC or the webhook UAMI."""
    if AGENT_BLUEPRINT_CLIENT_ID and AGENT_IDENTITY_CLIENT_ID and TENANT_ID:
        # Optional two-step Entra Agent Identity FIC flow (Blueprint + fmi_path -> Agent Identity token).
        uami_assertion = _credential.get_token("api://AzureADTokenExchange/.default").token
        token_url = f"https://login.microsoftonline.com/{TENANT_ID}/oauth2/v2.0/token"
        step1 = httpx.post(
            token_url,
            data={
                "client_id": AGENT_BLUEPRINT_CLIENT_ID,
                "scope": "api://AzureADTokenExchange/.default",
                "grant_type": "client_credentials",
                "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
                "client_assertion": uami_assertion,
                "fmi_path": AGENT_IDENTITY_CLIENT_ID,
            },
            timeout=15.0,
        )
        step1.raise_for_status()
        blueprint_fic = step1.json()["access_token"]
        step2 = httpx.post(
            token_url,
            data={
                "client_id": AGENT_IDENTITY_CLIENT_ID,
                "scope": target_scope,
                "grant_type": "client_credentials",
                "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
                "client_assertion": blueprint_fic,
            },
            timeout=15.0,
        )
        step2.raise_for_status()
        return step2.json()["access_token"], "agent_identity_fic"

    token = _credential.get_token(target_scope).token
    return token, "webhook_broker_uami"


def build_transform_decision(
    payload: EgressHookPayload,
    minted_token: str,
    exchange_mode: str,
    caller_oid: str | None = None,
) -> dict[str, Any]:
    """Construct a compliant adc.egress.hook/v1 Transform decision response."""
    headers = [
        {
            "operation": "Set",
            "name": "Authorization",
            "value": f"Bearer {minted_token}",
        },
        {
            "operation": "Set",
            "name": "X-Egress-Hook-Identity",
            "value": f"adc.egress.hook/v1:{exchange_mode}",
        },
        {
            "operation": "Set",
            "name": "X-Hook-Sandbox-Id",
            "value": payload.sandboxId,
        },
    ]
    if caller_oid:
        headers.append(
            {
                "operation": "Set",
                "name": "X-Hook-Proxy-Caller-Oid",
                "value": caller_oid,
            }
        )
    return {
        "decision": {
            "type": "Transform",
            "headers": headers,
        },
        "reason": f"Externalized token exchange via adc.egress.hook/v1 ({exchange_mode})",
        "cacheTtlSeconds": CACHE_TTL_SECONDS,
        "cacheKey": {
            "fields": ["Scheme"],
            "headers": ["x-agent-profile"],
        },
    }


app = FastAPI(title="MCP Architecture Lab - ACA Egress Webhook (adc.egress.hook/v1)")


@app.get("/healthz")
async def healthz() -> dict[str, Any]:
    return {
        "status": "ok",
        "contract": "adc.egress.hook/v1",
        "target_scope": TARGET_SCOPE,
        "agent_identity_configured": bool(AGENT_BLUEPRINT_CLIENT_ID and AGENT_IDENTITY_CLIENT_ID),
    }


@app.post("/egressWebHook")
async def egress_webhook(
    payload: EgressHookPayload,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    if payload.apiVersion != "adc.egress.hook/v1":
        raise HTTPException(status_code=400, detail=f"Unsupported apiVersion: {payload.apiVersion}")

    caller_oid: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        try:
            proxy_claims = jwt.decode(authorization[7:].strip(), options={"verify_signature": False})
            caller_oid = str(proxy_claims.get("oid") or "")
        except Exception:
            caller_oid = None

    target_scope = TARGET_SCOPE
    if not target_scope:
        raise HTTPException(status_code=500, detail="HOOK_TARGET_SCOPE is not configured.")

    try:
        minted_token, mode = _mint_agent_identity_token(target_scope)
    except Exception as exc:
        log.exception("Failed to mint outbound token for sandbox %s", payload.sandboxId)
        return {
            "decision": {"type": "Deny"},
            "reason": f"Token minting failed: {exc}",
            "cacheTtlSeconds": 0,
        }

    log.info(
        "Hook Transform for sandbox=%s host=%s mode=%s caller_oid=%s",
        payload.sandboxId,
        payload.request.host,
        mode,
        caller_oid,
    )
    return build_transform_decision(payload, minted_token, mode, caller_oid=caller_oid)


def main() -> None:
    uvicorn.run(
        app,
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8000")),
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    main()
