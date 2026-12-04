"""ACA Sandbox Egress Policy YAML builders for zero-local-proxy MCP access."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse
import yaml


def _hostname(url: str) -> str:
    parsed = urlparse(url)
    return parsed.hostname or url


def managed_identity_transform_rule(
    *,
    name: str,
    host: str,
    identity_resource_id: str,
    resource: str,
    path: str | None = None,
) -> dict[str, Any]:
    """Build a Transform egress rule injecting a UserAssigned Managed Identity Bearer token.

    Important: `resource` must be the clean Entra resource/audience URI without `/.default`.
    """
    clean_resource = resource.removesuffix("/.default")
    match: dict[str, Any] = {"host": _hostname(host)}
    if path:
        match["path"] = path
    return {
        "name": name,
        "match": match,
        "action": {
            "type": "Transform",
            "headers": [
                {
                    "operation": "Set",
                    "name": "Authorization",
                    "valueRef": {
                        "managedIdentityRef": {
                            "type": "UserAssigned",
                            "identityResourceId": identity_resource_id,
                            "resource": clean_resource,
                            "format": "Bearer {value}",
                        }
                    },
                }
            ],
        },
    }


def webhook_hook_rule(
    *,
    name: str,
    host: str,
    webhook_endpoint: str,
    identity_resource_id: str,
    webhook_auth_resource: str,
    path: str | None = None,
    fail_behavior: str = "Deny",
    timeout_ms: int = 10000,
) -> dict[str, Any]:
    """Build a hookRef egress rule delegating token minting to an adc.egress.hook/v1 webhook."""
    match: dict[str, Any] = {"host": _hostname(host)}
    if path:
        match["path"] = path
    return {
        "name": name,
        "match": match,
        "hookRef": {
            "endpoint": webhook_endpoint,
            "failBehavior": fail_behavior,
            "timeoutMs": timeout_ms,
            "requestHeaders": ["x-agent-profile", "x-request-id"],
            "authHeaders": [
                {
                    "operation": "Set",
                    "name": "Authorization",
                    "valueRef": {
                        "managedIdentityRef": {
                            "type": "UserAssigned",
                            "identityResourceId": identity_resource_id,
                            "resource": webhook_auth_resource.removesuffix("/.default"),
                            "format": "Bearer {value}",
                        }
                    },
                }
            ],
        },
    }


def build_s1_egress_policy(
    *,
    readonly_uami_id: str,
    operator_uami_id: str,
    backend_resource: str,
    b1_private_url: str,
    b2_public_url: str,
    b3_hosted_url: str | None,
    foundry_host: str,
    aigw_host: str,
    webhook_endpoint: str | None = None,
    use_hook_for_b2: bool = False,
) -> dict[str, Any]:
    """Build the full default-Deny, Full-inspection ACA Sandbox egress policy."""
    rules: list[dict[str, Any]] = [
        {
            "name": "allow-ms-learn-anonymous",
            "match": {"host": "learn.microsoft.com", "path": "/api/mcp*"},
            "action": {"type": "Allow"},
        },
        managed_identity_transform_rule(
            name="b1-private-vnet-mcp-uami",
            host=b1_private_url,
            identity_resource_id=readonly_uami_id,
            resource=backend_resource,
        ),
    ]

    if use_hook_for_b2 and webhook_endpoint:
        rules.append(
            webhook_hook_rule(
                name="b2-public-mcp-agent-identity-hook",
                host=b2_public_url,
                webhook_endpoint=webhook_endpoint,
                identity_resource_id=readonly_uami_id,
                webhook_auth_resource=backend_resource,
            )
        )
    else:
        rules.append(
            managed_identity_transform_rule(
                name="b2-public-mcp-uami",
                host=b2_public_url,
                identity_resource_id=readonly_uami_id,
                resource=backend_resource,
            )
        )

    if b3_hosted_url:
        rules.append(
            managed_identity_transform_rule(
                name="b3-connector-hosted-mcp-uami",
                host=b3_hosted_url,
                identity_resource_id=readonly_uami_id,
                resource="https://apihub.azure.com",
            )
        )

    rules.extend(
        [
            managed_identity_transform_rule(
                name="s3-foundry-toolbox-uami",
                host=foundry_host,
                identity_resource_id=readonly_uami_id,
                resource="https://ai.azure.com",
            ),
            managed_identity_transform_rule(
                name="s4-aigw-readonly-uami",
                host=aigw_host,
                path="/default/toolservers/mcplab-readonly/*",
                identity_resource_id=readonly_uami_id,
                resource="https://azure-api.net/aigateway",
            ),
            managed_identity_transform_rule(
                name="s4-aigw-operator-uami",
                host=aigw_host,
                path="/default/toolservers/mcplab-operator/*",
                identity_resource_id=operator_uami_id,
                resource="https://azure-api.net/aigateway",
            ),
            managed_identity_transform_rule(
                name="s4-aigw-failopen-uami",
                host=aigw_host,
                path="/default/toolservers/mcplab-failopen/*",
                identity_resource_id=readonly_uami_id,
                resource="https://azure-api.net/aigateway",
            ),
            managed_identity_transform_rule(
                name="s5-aigw-hybrid-toolbox-uami",
                host=aigw_host,
                path="/default/toolservers/mcplab-hybrid-toolbox/*",
                identity_resource_id=readonly_uami_id,
                resource="https://azure-api.net/aigateway",
            ),
        ]
    )

    return {
        "defaultAction": "Deny",
        "trafficInspection": "Full",
        "rules": rules,
    }


def dump_policy_yaml(policy: dict[str, Any]) -> str:
    return yaml.safe_dump(policy, sort_keys=False)
