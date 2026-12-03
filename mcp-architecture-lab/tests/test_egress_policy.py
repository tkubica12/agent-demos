"""Unit tests for ACA Sandbox egress policy builders."""

from __future__ import annotations

from scripts.egress_policy import build_s1_egress_policy, managed_identity_transform_rule


def test_managed_identity_rule_strips_default_suffix():
    rule = managed_identity_transform_rule(
        name="test-rule",
        host="https://example.azure-api.net/default/toolservers/test/mcp",
        identity_resource_id="/subscriptions/sub/resourceGroups/rg/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id1",
        resource="https://azure-api.net/aigateway/.default",
    )
    ref = rule["action"]["headers"][0]["valueRef"]["managedIdentityRef"]
    assert ref["resource"] == "https://azure-api.net/aigateway"
    assert ref["format"] == "Bearer {value}"
    assert rule["match"]["host"] == "example.azure-api.net"


def test_build_s1_egress_policy_supports_hookref_toggle():
    policy = build_s1_egress_policy(
        readonly_uami_id="/subs/1/id-ro",
        operator_uami_id="/subs/1/id-op",
        backend_resource="api://1234",
        b1_private_url="https://b1.internal.azurecontainerapps.io/mcp",
        b2_public_url="https://b2.public.azurecontainerapps.io/mcp",
        b3_hosted_url="https://b3.connectors.azure.com/mcp",
        foundry_host="mcplab.services.ai.azure.com",
        aigw_host="mcplab.azure-api.net",
        webhook_endpoint="https://hook.public.azurecontainerapps.io/egressWebHook",
        use_hook_for_b2=True,
    )
    assert policy["defaultAction"] == "Deny"
    assert policy["trafficInspection"] == "Full"
    hook_rules = [r for r in policy["rules"] if "hookRef" in r]
    assert len(hook_rules) == 1
    assert hook_rules[0]["hookRef"]["endpoint"] == "https://hook.public.azurecontainerapps.io/egressWebHook"
    assert "action" not in hook_rules[0]
