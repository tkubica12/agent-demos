"""Unit tests for the shared FastMCP server."""

from __future__ import annotations

import time
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import pytest

from mcp_server import server


@pytest.fixture()
def rsa_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    pub_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    return priv_pem, pub_pem


def test_verify_entra_bearer_accepts_v2_delegated_and_v1_app_tokens(rsa_keypair, monkeypatch):
    priv_pem, pub_pem = rsa_keypair
    tenant = "11111111-1111-1111-1111-111111111111"
    backend_id = "22222222-2222-2222-2222-222222222222"
    monkeypatch.setattr(server, "ALLOWED_AUDIENCES", {backend_id, f"api://{backend_id}"})
    monkeypatch.setattr(
        server,
        "ALLOWED_ISSUERS",
        {f"https://login.microsoftonline.com/{tenant}/v2.0", f"https://sts.windows.net/{tenant}/"},
    )

    now = int(time.time())
    v2_user_token = jwt.encode(
        {
            "iss": f"https://login.microsoftonline.com/{tenant}/v2.0",
            "aud": backend_id,
            "oid": "user-oid-1",
            "preferred_username": "alice@contoso.com",
            "scp": "user_impersonation",
            "ver": "2.0",
            "exp": now + 300,
        },
        priv_pem,
        algorithm="RS256",
    )
    claims_v2 = server.verify_entra_bearer(v2_user_token, public_key=pub_pem)
    assert server.classify_identity(claims_v2) == "delegated_user"
    diag = server.extract_diagnostic_claims(claims_v2)
    assert diag["preferred_username"] == "alice@contoso.com"
    assert diag["scp"] == "user_impersonation"

    v1_mi_token = jwt.encode(
        {
            "iss": f"https://sts.windows.net/{tenant}/",
            "aud": f"api://{backend_id}",
            "oid": "uami-oid-2",
            "appid": "uami-client-2",
            "idtyp": "app",
            "ver": "1.0",
            "exp": now + 300,
        },
        priv_pem,
        algorithm="RS256",
    )
    claims_v1 = server.verify_entra_bearer(v1_mi_token, public_key=pub_pem)
    assert server.classify_identity(claims_v1) == "managed_identity_or_app"


def test_ticket_tools_read_and_write(monkeypatch):
    monkeypatch.setattr(server, "get_http_headers", lambda include_all=True: {})
    items = server.list_tickets()
    assert len(items) >= 3
    open_items = server.list_tickets(status="open")
    assert all(t["status"] == "open" for t in open_items)

    created = server.create_ticket(title="Test ticket", severity="high", service="fx")
    assert created["id"].startswith("INC-")
    assert created["title"] == "Test ticket"
    fetched = server.get_ticket(created["id"])
    assert fetched["id"] == created["id"]
