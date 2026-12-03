"""Shared FastMCP server deployed across B1 (Private VNet), B2 (Public ACA Express), and B3 (Connector Namespace Hosted BYO).

Exposes domain read/write tools (list_tickets, get_ticket, create_ticket) plus a `whoami()`
diagnostic tool that reports verified Entra JWT claims and egress/gateway hop headers.
"""

from __future__ import annotations

import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any

import jwt
from jwt import PyJWKClient
import uvicorn
from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_headers
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("mcplab.mcp_server")

SERVER_LABEL = os.getenv("MCP_SERVER_LABEL", "local-mcp")
AUTH_MODE = os.getenv("MCP_AUTH_MODE", "entra").strip().lower()
TENANT_ID = os.getenv("AZURE_TENANT_ID", "").strip()
BACKEND_CLIENT_ID = os.getenv("BACKEND_CLIENT_ID", "").strip()
ALLOWED_AUDIENCES = {
    item.strip()
    for item in os.getenv("MCP_ALLOWED_AUDIENCES", "").split(",")
    if item.strip()
}
if BACKEND_CLIENT_ID:
    ALLOWED_AUDIENCES.add(BACKEND_CLIENT_ID)
    ALLOWED_AUDIENCES.add(f"api://{BACKEND_CLIENT_ID}")

ALLOWED_ISSUERS = {
    item.strip()
    for item in os.getenv("MCP_ALLOWED_ISSUERS", "").split(",")
    if item.strip()
}
if TENANT_ID and not ALLOWED_ISSUERS:
    ALLOWED_ISSUERS = {
        f"https://login.microsoftonline.com/{TENANT_ID}/v2.0",
        f"https://sts.windows.net/{TENANT_ID}/",
    }

JWKS_URL = os.getenv(
    "MCP_JWKS_URL",
    f"https://login.microsoftonline.com/{TENANT_ID}/discovery/v2.0/keys" if TENANT_ID else "",
)

_jwks_client: PyJWKClient | None = PyJWKClient(JWKS_URL) if JWKS_URL else None
_tickets_lock = threading.Lock()
_tickets: dict[str, dict[str, Any]] = {
    "INC-1001": {
        "id": "INC-1001",
        "title": "SEPA settlement queue latency spike",
        "severity": "high",
        "service": "payments",
        "status": "open",
        "created_by": "seed@contoso.local",
        "backend": SERVER_LABEL,
    },
    "INC-1002": {
        "id": "INC-1002",
        "title": "Card authorization webhook retry burst",
        "severity": "medium",
        "service": "cards",
        "status": "open",
        "created_by": "seed@contoso.local",
        "backend": SERVER_LABEL,
    },
    "INC-1003": {
        "id": "INC-1003",
        "title": "Overnight FX rate feed reconciled",
        "severity": "low",
        "service": "treasury",
        "status": "resolved",
        "created_by": "seed@contoso.local",
        "backend": SERVER_LABEL,
    },
}


def verify_entra_bearer(token: str, *, jwks_client: PyJWKClient | None = None, public_key: str | None = None) -> dict[str, Any]:
    """Verify an Entra ID v1 or v2 JWT against JWKS (or an explicit test public key)."""
    if public_key is not None:
        key: Any = public_key
    else:
        client = jwks_client or _jwks_client
        if client is None:
            raise ValueError("MCP_JWKS_URL or AZURE_TENANT_ID must be configured for Entra JWT validation.")
        key = client.get_signing_key_from_jwt(token).key

    decode_kwargs: dict[str, Any] = {
        "algorithms": ["RS256"],
        "options": {"verify_aud": bool(ALLOWED_AUDIENCES), "verify_iss": False},
    }
    if ALLOWED_AUDIENCES:
        decode_kwargs["audience"] = sorted(ALLOWED_AUDIENCES)

    claims = jwt.decode(token, key, **decode_kwargs)
    if ALLOWED_ISSUERS:
        issuer = str(claims.get("iss", ""))
        if issuer not in ALLOWED_ISSUERS:
            raise jwt.InvalidIssuerError(f"Issuer '{issuer}' is not in allowed issuers.")
    return claims


def classify_identity(claims: dict[str, Any]) -> str:
    """Classify the Entra identity kind from token claims."""
    if not claims:
        return "unauthenticated"
    if claims.get("xms_act_fct") or claims.get("xms_sub_fct"):
        return "agent_identity_or_agent_user"
    if claims.get("upn") or claims.get("preferred_username") or claims.get("scp"):
        return "delegated_user"
    if claims.get("idtyp") == "app" or claims.get("oid"):
        return "managed_identity_or_app"
    return "unknown"


def extract_diagnostic_claims(claims: dict[str, Any]) -> dict[str, Any]:
    """Return the standardized diagnostic subset of JWT claims."""
    exp = claims.get("exp")
    expires_utc = (
        datetime.fromtimestamp(int(exp), tz=timezone.utc).isoformat()
        if isinstance(exp, (int, float))
        else None
    )
    return {
        "aud": claims.get("aud"),
        "iss": claims.get("iss"),
        "tid": claims.get("tid"),
        "oid": claims.get("oid"),
        "sub": claims.get("sub"),
        "appid": claims.get("appid"),
        "azp": claims.get("azp"),
        "upn": claims.get("upn"),
        "preferred_username": claims.get("preferred_username"),
        "name": claims.get("name"),
        "roles": claims.get("roles"),
        "scp": claims.get("scp"),
        "idtyp": claims.get("idtyp"),
        "ver": claims.get("ver"),
        "xms_idrel": claims.get("xms_idrel"),
        "expires_utc": expires_utc,
    }


def _extract_bearer(headers: dict[str, str]) -> str | None:
    auth = headers.get("authorization") or headers.get("Authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def _inspect_current_request(headers: dict[str, str]) -> dict[str, Any]:
    token = _extract_bearer(headers)
    verified = False
    claims: dict[str, Any] = {}
    verify_error: str | None = None

    if token:
        if AUTH_MODE == "entra":
            try:
                claims = verify_entra_bearer(token)
                verified = True
            except Exception as exc:
                verify_error = str(exc)
        elif AUTH_MODE == "connector_hosted":
            # Connector Namespace terminates inbound Entra auth at its gateway edge;
            # verify if it matches our tenant JWKS, otherwise decode unverified for observability.
            if _jwks_client is not None:
                try:
                    claims = verify_entra_bearer(token)
                    verified = True
                except Exception as exc:
                    verify_error = f"edge-token-not-backend-aud: {exc}"
                    try:
                        claims = jwt.decode(token, options={"verify_signature": False})
                    except Exception:
                        claims = {}
            else:
                try:
                    claims = jwt.decode(token, options={"verify_signature": False})
                except Exception:
                    claims = {}
        else:
            try:
                claims = jwt.decode(token, options={"verify_signature": False})
            except Exception:
                claims = {}

    interesting_headers = {
        k.lower(): v
        for k, v in headers.items()
        if k.lower().startswith(("x-egress-", "x-hook-", "x-ms-", "x-forwarded-", "x-agent-"))
    }
    return {
        "server_label": SERVER_LABEL,
        "auth_mode": AUTH_MODE,
        "authenticated": bool(claims) or AUTH_MODE == "connector_hosted",
        "token_present": bool(token),
        "token_verified": verified,
        "verify_error": verify_error,
        "identity_kind": classify_identity(claims),
        "claims": extract_diagnostic_claims(claims) if claims else {},
        "observed_headers": interesting_headers,
        "header_names": sorted(k.lower() for k in headers.keys() if k.lower() != "authorization"),
    }


class EntraAuthMiddleware(BaseHTTPMiddleware):
    """Enforce Entra JWT verification on /mcp when MCP_AUTH_MODE=entra."""

    async def dispatch(self, request: Request, call_next):
        if request.url.path == "/healthz" or AUTH_MODE != "entra":
            return await call_next(request)
        token = _extract_bearer(dict(request.headers))
        if not token:
            return JSONResponse(
                {"error": "unauthorized", "detail": "Missing Authorization: Bearer token."},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            claims = verify_entra_bearer(token)
            request.state.jwt_claims = claims
        except Exception as exc:
            log.warning("Rejected bearer token on %s: %s", SERVER_LABEL, exc)
            return JSONResponse(
                {"error": "invalid_token", "detail": str(exc)},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        return await call_next(request)


mcp = FastMCP(
    name=f"mcplab-{SERVER_LABEL}",
    instructions=(
        f"MCP Architecture Lab backend ({SERVER_LABEL}). "
        "Provides read/write incident tickets and whoami() identity diagnostics."
    ),
)


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
def whoami() -> dict[str, Any]:
    """Return verified incoming JWT claims and proxy/hook headers observed by this MCP backend."""
    headers = get_http_headers(include_all=True)
    return _inspect_current_request(headers)


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
def list_tickets(status: str | None = None) -> list[dict[str, Any]]:
    """List operational tickets, optionally filtered by status ('open' or 'resolved')."""
    with _tickets_lock:
        items = list(_tickets.values())
    if status:
        normalized = status.strip().lower()
        items = [t for t in items if t["status"].lower() == normalized]
    return items


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
def get_ticket(ticket_id: str) -> dict[str, Any]:
    """Fetch one operational ticket by its ID (for example, INC-1001)."""
    with _tickets_lock:
        ticket = _tickets.get(ticket_id.strip().upper())
    if ticket is None:
        return {"error": "not_found", "ticket_id": ticket_id, "backend": SERVER_LABEL}
    return ticket


@mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "openWorldHint": False})
def create_ticket(title: str, severity: str = "medium", service: str = "payments") -> dict[str, Any]:
    """Create a new operational ticket tagged with the verified caller identity."""
    headers = get_http_headers(include_all=True)
    caller = _inspect_current_request(headers)
    claims = caller.get("claims") or {}
    actor = (
        claims.get("preferred_username")
        or claims.get("upn")
        or claims.get("oid")
        or caller.get("observed_headers", {}).get("x-ms-client-principal-name")
        or "anonymous"
    )
    with _tickets_lock:
        next_num = 1001 + len(_tickets)
        ticket_id = f"INC-{next_num}"
        ticket = {
            "id": ticket_id,
            "title": title,
            "severity": severity.lower(),
            "service": service.lower(),
            "status": "open",
            "created_by": actor,
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "backend": SERVER_LABEL,
        }
        _tickets[ticket_id] = ticket
    return ticket


@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(_: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "ok",
            "server_label": SERVER_LABEL,
            "auth_mode": AUTH_MODE,
            "allowed_audiences": sorted(ALLOWED_AUDIENCES),
        }
    )


app = mcp.http_app(path="/mcp", stateless_http=True, json_response=True)
app.add_middleware(EntraAuthMiddleware)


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
