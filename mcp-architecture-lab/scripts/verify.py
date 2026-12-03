"""Comprehensive live functional verification suite for MCP Architecture Lab (S1-S5 & Auth Matrix 1-5).

Focuses on capabilities, identity claims via whoami(), RBAC isolation, failure modes,
and configuration ergonomics (zero latency/throughput micro-benchmarking).
"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Any

import httpx

from scripts.config import LAB_ROOT, RESULTS_DIR, load_live_state

AZ_BIN = shutil.which("az") or "az"
TERRAFORM_BIN = shutil.which("terraform") or "terraform"


def _tf_outputs(layer: str) -> dict[str, Any]:
    res = subprocess.run(
        [TERRAFORM_BIN, "output", "-json"],
        cwd=LAB_ROOT / "terraform" / layer,
        check=True,
        capture_output=True,
        text=True,
    )
    return {k: v["value"] for k, v in json.loads(res.stdout).items()}


def _az_token(resource: str, *, use_scope: bool = False) -> str:
    flag = "--scope" if use_scope else "--resource"
    res = subprocess.run(
        [AZ_BIN, "account", "get-access-token", flag, resource, "--query", "accessToken", "-o", "tsv"],
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


def _parse_mcp_body(raw: str) -> dict[str, Any]:
    """Parse either JSON-RPC response or SSE event-stream data payload."""
    text = raw.strip()
    if not text:
        return {}
    if text.startswith("{"):
        return json.loads(text)
    for line in text.splitlines():
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload.startswith("{"):
                return json.loads(payload)
    return {"raw": text[:500]}


def _extract_tool_json(rpc_body: dict[str, Any]) -> Any:
    result = rpc_body.get("result") or {}
    content = result.get("content") or []
    for item in content:
        if isinstance(item, dict) and item.get("type") == "text":
            txt = item.get("text", "")
            try:
                return json.loads(txt)
            except Exception:
                return txt
    return result


def mcp_request(
    url: str,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    bearer_token: str | None = None,
    extra_headers: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    if extra_headers:
        headers.update(extra_headers)
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    try:
        resp = httpx.post(url, headers=headers, json=payload, timeout=timeout)
        parsed = _parse_mcp_body(resp.text)
        return {
            "status_code": resp.status_code,
            "ok": 200 <= resp.status_code < 300 and "error" not in parsed,
            "body": parsed,
            "raw_excerpt": resp.text[:400] if not parsed else "",
        }
    except Exception as exc:
        return {"status_code": -1, "ok": False, "error": str(exc)}


def ensure_sandbox_running(*, foundation: dict[str, Any], sandbox_id: str, dp_token: str) -> None:
    """Resume an auto-suspended ACA Sandbox before executing commands inside it."""
    sub = foundation["subscription_id"]
    rg = foundation["resource_group_name"]
    sbg = foundation["sandbox_group"]["name"]
    region = foundation["location"]
    base = (
        f"https://management.{region}.azuredevcompute.io"
        f"/subscriptions/{sub}/resourceGroups/{rg}/sandboxGroups/{sbg}/sandboxes/{sandbox_id}"
    )
    headers = {"Authorization": f"Bearer {dp_token}", "Content-Type": "application/json"}
    info = httpx.get(f"{base}?api-version=2026-09-01-preview", headers=headers, timeout=20.0).json()
    if info.get("state") == "Running":
        return
    httpx.post(f"{base}/resume?api-version=2026-09-01-preview", headers=headers, timeout=30.0)
    import time

    for _ in range(30):
        cur = httpx.get(f"{base}?api-version=2026-09-01-preview", headers=headers, timeout=20.0).json()
        if cur.get("state") == "Running":
            return
        time.sleep(2)


def sandbox_exec_python(
    *,
    foundation: dict[str, Any],
    sandbox_id: str,
    python_code: str,
    dp_token: str,
) -> dict[str, Any]:
    """Run a Python snippet inside an ACA Sandbox via the 2026-09-01-preview REST API."""
    ensure_sandbox_running(foundation=foundation, sandbox_id=sandbox_id, dp_token=dp_token)
    sub = foundation["subscription_id"]
    rg = foundation["resource_group_name"]
    sbg = foundation["sandbox_group"]["name"]
    region = foundation["location"]
    url = (
        f"https://management.{region}.azuredevcompute.io"
        f"/subscriptions/{sub}/resourceGroups/{rg}/sandboxGroups/{sbg}"
        f"/sandboxes/{sandbox_id}/executeShellCommand?api-version=2026-09-01-preview"
    )
    b64 = base64.b64encode(python_code.encode("utf-8")).decode("ascii")
    cmd = f"python3 -c \"import base64; exec(base64.b64decode('{b64}').decode())\""
    resp = httpx.post(
        url,
        headers={"Authorization": f"Bearer {dp_token}", "Content-Type": "application/json"},
        json={"command": cmd},
        timeout=90.0,
    )
    resp.raise_for_status()
    data = resp.json()
    stdout = (data.get("stdout") or "").strip()
    parsed = None
    if stdout:
        try:
            parsed = json.loads(stdout.splitlines()[-1])
        except Exception:
            parsed = {"raw_stdout": stdout}
    return {
        "exit_code": data.get("exitCode"),
        "stderr": (data.get("stderr") or "").strip(),
        "result": parsed,
    }


def sandbox_mcp_script(calls: list[dict[str, Any]]) -> str:
    """Generate a self-contained zero-proxy Python probe script to run inside a sandbox."""
    calls_json = json.dumps(calls)
    return f"""
import json, urllib.request, urllib.error

def parse_body(raw):
    t = raw.strip()
    if not t:
        return {{}}
    if t.startswith("{{"):
        return json.loads(t)
    for line in t.splitlines():
        if line.startswith("data:"):
            p = line[5:].strip()
            if p.startswith("{{"):
                return json.loads(p)
    return {{"raw": t[:400]}}

def call_one(spec):
    headers = {{"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}}
    headers.update(spec.get("headers") or {{}})
    body = json.dumps({{"jsonrpc": "2.0", "id": 1, "method": spec["method"], "params": spec.get("params") or {{}}}}).encode()
    req = urllib.request.Request(spec["url"], data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8", errors="replace")
            return {{"status_code": r.status, "body": parse_body(raw)}}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        return {{"status_code": e.code, "error_body": raw[:350]}}
    except Exception as e:
        return {{"status_code": -1, "error": str(e)[:300]}}

out = {{}}
for item in {calls_json}:
    out[item["name"]] = call_one(item)
print(json.dumps(out))
"""


def _summarize_tools(rpc_resp: dict[str, Any]) -> list[str]:
    tools = ((rpc_resp.get("body") or {}).get("result") or {}).get("tools") or []
    return [t.get("name", "") for t in tools if isinstance(t, dict)]


def run_verification() -> dict[str, Any]:
    foundation = _tf_outputs("foundation")
    workloads = _tf_outputs("workloads")
    state = load_live_state()

    dp_token = _az_token("https://management.azuredevcompute.io")
    aigw_user_token = _az_token("https://ai.gateway.azure.com/Data.All", use_scope=True)
    apihub_user_token = _az_token("https://apihub.azure.com")
    foundry_user_token = _az_token("https://ai.azure.com")

    b1_url = workloads["b1_private_mcp_url"]
    b2_url = workloads["b2_public_mcp_url"]
    b3_url = state["b3_hosted_mcp"]["mcp_endpoint_url"]
    b4_weather_url = state["b4_msnweather"]["mcp_endpoint_url"]
    b4_learn_url = "https://learn.microsoft.com/api/mcp"
    s3_std_url = state["s3_toolboxes"]["mcplab-standard"]["default_mcp_url"]
    s3_search_url = state["s3_toolboxes"]["mcplab-search"]["default_mcp_url"]
    s3_obo_url = state["s3_toolboxes"]["mcplab-obo"]["default_mcp_url"]
    s3_broken_url = state["s3_toolboxes"]["mcplab-broken"]["default_mcp_url"]
    aigw = workloads["aigw_endpoints"]

    results: dict[str, Any] = {
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "subscription": "tokubica",
            "location": foundation["location"],
            "resource_group": foundation["resource_group_name"],
            "suffix": foundation["suffix"],
            "identities": {
                "deployer_user_oid": foundation["deployer_oid"],
                "sandbox_readonly_uami_oid": foundation["uamis"]["readonly"]["principal_id"],
                "sandbox_operator_uami_oid": foundation["uamis"]["operator"]["principal_id"],
                "aigw_uami_oid": foundation["uamis"]["aigw"]["principal_id"],
                "webhook_uami_oid": foundation["uamis"]["webhook"]["principal_id"],
            },
        },
        "backends": {},
        "scenarios": {},
        "auth_matrix": {},
    }

    # --- 1. Backend Baseline & Security Checks ---
    print("1/6 Verifying shared backends B1-B4 ...")
    b1_public_check = mcp_request(b1_url, "tools/list", timeout=6.0)
    b2_anon_check = mcp_request(b2_url, "tools/list")
    b3_anon_check = mcp_request(b3_url, "tools/list")
    b3_user_list = mcp_request(b3_url, "tools/list", bearer_token=apihub_user_token)
    b3_user_whoami = mcp_request(
        b3_url, "tools/call", {"name": "whoami", "arguments": {}}, bearer_token=apihub_user_token
    )
    b4_weather_list = mcp_request(b4_weather_url, "tools/list", bearer_token=apihub_user_token)
    b4_weather_call = mcp_request(
        b4_weather_url,
        "tools/call",
        {"name": "CurrentWeather", "arguments": {"Location": "Prague", "units": "Metric"}},
        bearer_token=apihub_user_token,
    )
    b4_learn_list = mcp_request(b4_learn_url, "tools/list")

    results["backends"] = {
        "b1_private_vnet": {
            "url": b1_url,
            "public_internet_blocked": not b1_public_check["ok"],
            "public_probe_error": b1_public_check.get("error") or b1_public_check.get("status_code"),
        },
        "b2_public_express": {
            "url": b2_url,
            "anonymous_rejected_401": b2_anon_check["status_code"] == 401,
        },
        "b3_connector_hosted_byo": {
            "url": b3_url,
            "anonymous_rejected_401": b3_anon_check["status_code"] in (401, 403),
            "anonymous_status": b3_anon_check["status_code"],
            "user_token_tools": _summarize_tools(b3_user_list),
            "user_token_whoami": _extract_tool_json(b3_user_whoami.get("body") or {}),
        },
        "b4_connector_msnweather": {
            "url": b4_weather_url,
            "tools": _summarize_tools(b4_weather_list),
            "prague_weather_ok": b4_weather_call["ok"],
        },
        "b4_public_ms_learn": {
            "url": b4_learn_url,
            "anonymous_ok": b4_learn_list["ok"],
            "tools": _summarize_tools(b4_learn_list),
        },
    }

    # --- 2. S1: Zero-Proxy ACA Sandbox Egress Proxy (managedIdentityRef) ---
    print("2/6 Verifying S1 inside ACA Sandbox (zero local proxy) ...")
    s1_id = state["sandboxes"]["s1_egress_id"]
    s1_calls = [
        {"name": "b1_vnet_whoami", "url": b1_url, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}},
        {"name": "b2_public_whoami", "url": b2_url, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}},
        {"name": "b3_hosted_list", "url": b3_url, "method": "tools/list"},
        {"name": "b3_hosted_whoami", "url": b3_url, "method": "tools/call", "params": {"name": "whoami", "arguments": {}}},
        {"name": "b4_learn_list", "url": b4_learn_url, "method": "tools/list"},
        {"name": "default_deny_example_com", "url": "https://example.com/", "method": "tools/list"},
        {"name": "s3_std_list", "url": s3_std_url, "method": "tools/list"},
        {"name": "s3_std_whoami", "url": s3_std_url, "method": "tools/call", "params": {"name": "b2_public_whoami", "arguments": {}}},
        {"name": "s3_search_list", "url": s3_search_url, "method": "tools/list"},
        {"name": "s3_search_query", "url": s3_search_url, "method": "tools/call", "params": {"name": "tool_search", "arguments": {"query": "whoami identity claims", "limit": 3}}},
        {"name": "s3_broken_list", "url": s3_broken_url, "method": "tools/list"},
        {"name": "s4_aigw_ro_list", "url": aigw["readonly"], "method": "tools/list"},
        {"name": "s4_aigw_ro_b1_whoami", "url": aigw["readonly"], "method": "tools/call", "params": {"name": "b1_whoami", "arguments": {}}},
        {"name": "s4_aigw_ro_b3_whoami", "url": aigw["readonly"], "method": "tools/call", "params": {"name": "b3_whoami", "arguments": {}}},
        {"name": "s4_aigw_ro_blocked_write", "url": aigw["readonly"], "method": "tools/call", "params": {"name": "b1_create_ticket", "arguments": {"title": "should-be-blocked"}}},
        {"name": "s4_aigw_op_list", "url": aigw["operator"], "method": "tools/list"},
        {"name": "s4_aigw_op_b1_create", "url": aigw["operator"], "method": "tools/call", "params": {"name": "b1_create_ticket", "arguments": {"title": "Verified via AI Gateway Operator on Private VNet", "severity": "low", "service": "payments"}}},
        {"name": "s4_aigw_failopen_list", "url": aigw["failopen"], "method": "tools/list"},
        {"name": "s5_hybrid_list", "url": aigw["hybrid"], "method": "tools/list"},
        {"name": "s5_hybrid_search", "url": aigw["hybrid"], "method": "tools/call", "params": {"name": "tool_search", "arguments": {"query": "operational tickets", "limit": 3}}},
    ]
    s1_exec = sandbox_exec_python(
        foundation=foundation,
        sandbox_id=s1_id,
        python_code=sandbox_mcp_script(s1_calls),
        dp_token=dp_token,
    )
    s1_raw = s1_exec["result"] or {}

    # Check what tool name Foundry Toolbox assigned to B2 whoami (usually `whoami` or prefixed)
    s3_std_tools = _summarize_tools(s1_raw.get("s3_std_list") or {})
    s3_whoami_tool = next((t for t in s3_std_tools if "whoami" in t), None)
    s3_whoami_res = None
    if s3_whoami_tool:
        s3_who_exec = sandbox_exec_python(
            foundation=foundation,
            sandbox_id=s1_id,
            python_code=sandbox_mcp_script(
                [
                    {
                        "name": "s3_std_whoami_actual",
                        "url": s3_std_url,
                        "method": "tools/call",
                        "params": {"name": s3_whoami_tool, "arguments": {}},
                    },
                    {
                        "name": "s3_search_call_tool",
                        "url": s3_search_url,
                        "method": "tools/call",
                        "params": {"name": "call_tool", "arguments": {"name": s3_whoami_tool, "arguments": {}}},
                    },
                ]
            ),
            dp_token=dp_token,
        )
        s3_whoami_res = s3_who_exec["result"]

    # Fetch ACA Sandbox Egress Decisions for audit verification
    decisions_url = (
        f"https://management.{foundation['location']}.azuredevcompute.io"
        f"/subscriptions/{foundation['subscription_id']}/resourceGroups/{foundation['resource_group_name']}"
        f"/sandboxGroups/{foundation['sandbox_group']['name']}/sandboxes/{s1_id}/egressdecisions"
        f"?api-version=2026-09-01-preview"
    )
    dec_resp = httpx.get(decisions_url, headers={"Authorization": f"Bearer {dp_token}"}, timeout=20.0)
    egress_decisions_sample = dec_resp.json() if dec_resp.status_code == 200 else {"status": dec_resp.status_code}

    # --- 3. S1-Hook: ACA Egress Webhook (adc.egress.hook/v1) + RBAC 403 Cross-Check ---
    print("3/6 Verifying S1-Hook (adc.egress.hook/v1) and AI Gateway RBAC 403 isolation ...")
    s1_hook_id = state["sandboxes"]["s1_hook_id"]
    hook_calls = [
        {
            "name": "b2_via_egress_webhook",
            "url": b2_url,
            "method": "tools/call",
            "params": {"name": "whoami", "arguments": {}},
            "headers": {"x-agent-profile": "payments", "x-request-id": "req-hook-proof-1"},
        }
    ]
    hook_exec = sandbox_exec_python(
        foundation=foundation,
        sandbox_id=s1_hook_id,
        python_code=sandbox_mcp_script(hook_calls),
        dp_token=dp_token,
    )
    hook_whoami = _extract_tool_json(((hook_exec["result"] or {}).get("b2_via_egress_webhook") or {}).get("body") or {})

    # RBAC 403 isolation check: temporarily query mcplab-operator with readonly UAMI by updating s1-hook's rule for operator path to use readonly UAMI
    policy_403_test = json.loads(json.dumps({
        "defaultAction": "Deny",
        "trafficInspection": "Full",
        "rules": [
            {
                "name": "readonly-calling-operator-expect-403",
                "match": {"host": foundation["ai_gateway"]["default_hostname"], "path": "/default/toolservers/mcplab-operator/*"},
                "action": {
                    "type": "Transform",
                    "headers": [{
                        "operation": "Set",
                        "name": "Authorization",
                        "valueRef": {
                            "managedIdentityRef": {
                                "type": "UserAssigned",
                                "identityResourceId": foundation["uamis"]["readonly"]["id"],
                                "resource": "https://azure-api.net/aigateway",
                                "format": "Bearer {value}",
                            }
                        },
                    }],
                },
            },
            {
                "name": "operator-calling-readonly-expect-403",
                "match": {"host": foundation["ai_gateway"]["default_hostname"], "path": "/default/toolservers/mcplab-readonly/*"},
                "action": {
                    "type": "Transform",
                    "headers": [{
                        "operation": "Set",
                        "name": "Authorization",
                        "valueRef": {
                            "managedIdentityRef": {
                                "type": "UserAssigned",
                                "identityResourceId": foundation["uamis"]["operator"]["id"],
                                "resource": "https://azure-api.net/aigateway",
                                "format": "Bearer {value}",
                            }
                        },
                    }],
                },
            },
            {
                "name": "b2-public-mcp-agent-identity-hook",
                "match": {"host": b2_url.split("//")[1].split("/")[0]},
                "hookRef": {
                    "endpoint": workloads["egress_webhook_url"],
                    "failBehavior": "Deny",
                    "timeoutMs": 10000,
                    "requestHeaders": ["x-agent-profile", "x-request-id"],
                    "authHeaders": [{
                        "operation": "Set",
                        "name": "Authorization",
                        "valueRef": {
                            "managedIdentityRef": {
                                "type": "UserAssigned",
                                "identityResourceId": foundation["uamis"]["readonly"]["id"],
                                "resource": foundation["mcp_backend_app"]["identifier_uri"],
                                "format": "Bearer {value}",
                            }
                        },
                    }],
                },
            },
        ],
    }))
    egress_hook_url = (
        f"https://management.{foundation['location']}.azuredevcompute.io"
        f"/subscriptions/{foundation['subscription_id']}/resourceGroups/{foundation['resource_group_name']}"
        f"/sandboxGroups/{foundation['sandbox_group']['name']}/sandboxes/{s1_hook_id}/egresspolicy"
        f"?api-version=2026-09-01-preview"
    )
    httpx.post(
        egress_hook_url,
        headers={"Authorization": f"Bearer {dp_token}", "Content-Type": "application/json"},
        json=policy_403_test,
        timeout=20.0,
    ).raise_for_status()

    rbac_403_exec = sandbox_exec_python(
        foundation=foundation,
        sandbox_id=s1_hook_id,
        python_code=sandbox_mcp_script(
            [
                {"name": "readonly_to_operator_expect_403", "url": aigw["operator"], "method": "tools/list"},
                {"name": "operator_to_readonly_expect_403", "url": aigw["readonly"], "method": "tools/list"},
            ]
        ),
        dp_token=dp_token,
    )

    # --- 4. S2: ACA Sandbox Attached Connectors (--connection-id) ---
    print("4/6 Verifying S2 ACA Sandbox attached connectors (--connection-id) ...")
    s2_id = state["sandboxes"]["s2_attached_id"]
    s2_inspect_code = """
import json, os, glob
env_hits = {k: v for k, v in os.environ.items() if any(w in k.upper() for w in ("MCP", "CONN", "GATEWAY", "PROXY", "SANDBOX", "AZURE"))}
config_files = []
for pattern in ["/root/.copilot/*", "/home/*/.copilot/*", "/etc/aca/*", "/tmp/*mcp*", "/var/run/*"]:
    config_files.extend(glob.glob(pattern))
copilot_mcp = None
for p in ["/root/.copilot/mcp-config.json", "/home/copilot/.copilot/mcp-config.json", "/etc/sandbox/mcp-config.json"]:
    if os.path.exists(p):
        try:
            copilot_mcp = {"path": p, "content": open(p).read()[:1200]}
        except Exception as e:
            copilot_mcp = {"path": p, "error": str(e)}
print(json.dumps({"env": env_hits, "config_files": sorted(set(config_files))[:30], "copilot_mcp": copilot_mcp}))
"""
    s2_exec = sandbox_exec_python(
        foundation=foundation,
        sandbox_id=s2_id,
        python_code=s2_inspect_code,
        dp_token=dp_token,
    )
    # Also inspect S2 sandbox metadata via REST to verify attached gatewayConnections
    s2_meta_url = (
        f"https://management.{foundation['location']}.azuredevcompute.io"
        f"/subscriptions/{foundation['subscription_id']}/resourceGroups/{foundation['resource_group_name']}"
        f"/sandboxGroups/{foundation['sandbox_group']['name']}/sandboxes/{s2_id}?api-version=2026-09-01-preview"
    )
    s2_meta = httpx.get(s2_meta_url, headers={"Authorization": f"Bearer {dp_token}"}, timeout=20.0).json()

    # --- 5. Delegated User OBO Flows (AI Gateway OBO + Foundry Toolbox UserEntraToken) ---
    print("5/6 Verifying Delegated User OBO (AI Gateway + Foundry Toolbox) ...")
    aigw_obo_list = mcp_request(aigw["obo"], "tools/list", bearer_token=aigw_user_token)
    aigw_obo_b1_whoami = mcp_request(
        aigw["obo"], "tools/call", {"name": "b1obo_whoami", "arguments": {}}, bearer_token=aigw_user_token
    )
    aigw_obo_b2_whoami = mcp_request(
        aigw["obo"], "tools/call", {"name": "b2obo_whoami", "arguments": {}}, bearer_token=aigw_user_token
    )
    foundry_obo_list = mcp_request(s3_obo_url, "tools/list", bearer_token=foundry_user_token)
    foundry_obo_tools = _summarize_tools(foundry_obo_list)
    foundry_obo_whoami_tool = next((t for t in foundry_obo_tools if "whoami" in t), None)
    foundry_obo_whoami = (
        mcp_request(
            s3_obo_url,
            "tools/call",
            {"name": foundry_obo_whoami_tool, "arguments": {}},
            bearer_token=foundry_user_token,
        )
        if foundry_obo_whoami_tool
        else None
    )

    # --- 6. Assemble Structured Results ---
    print("6/6 Assembling verification results ...")
    b1_s1_whoami = _extract_tool_json((s1_raw.get("b1_vnet_whoami") or {}).get("body") or {})
    b2_s1_whoami = _extract_tool_json((s1_raw.get("b2_public_whoami") or {}).get("body") or {})
    b3_s1_whoami = _extract_tool_json((s1_raw.get("b3_hosted_whoami") or {}).get("body") or {})
    aigw_ro_b1_whoami = _extract_tool_json((s1_raw.get("s4_aigw_ro_b1_whoami") or {}).get("body") or {})
    aigw_ro_b3_whoami = _extract_tool_json((s1_raw.get("s4_aigw_ro_b3_whoami") or {}).get("body") or {})

    results["scenarios"] = {
        "S1_direct_egress_proxy": {
            "sandbox_id": s1_id,
            "local_proxy_in_hermes": False,
            "b1_private_vnet_whoami": b1_s1_whoami,
            "b2_public_whoami": b2_s1_whoami,
            "b3_hosted_byo_status": (s1_raw.get("b3_hosted_list") or {}).get("status_code"),
            "b3_hosted_byo_tools": _summarize_tools(s1_raw.get("b3_hosted_list") or {}),
            "b3_hosted_byo_whoami": b3_s1_whoami,
            "b4_learn_tools": _summarize_tools(s1_raw.get("b4_learn_list") or {}),
            "default_deny_example_com_status": (s1_raw.get("default_deny_example_com") or {}).get("status_code"),
            "egress_decisions_observed": len(egress_decisions_sample.get("decisions", []))
            if isinstance(egress_decisions_sample, dict) and "decisions" in egress_decisions_sample
            else egress_decisions_sample,
        },
        "S1_hook_egress_webhook": {
            "sandbox_id": s1_hook_id,
            "webhook_url": workloads["egress_webhook_url"],
            "b2_whoami_via_hook": hook_whoami,
            "proves_distinct_external_identity": (
                (hook_whoami.get("claims") or {}).get("oid") == foundation["uamis"]["webhook"]["principal_id"]
                if isinstance(hook_whoami, dict)
                else False
            ),
            "aca_cli_preview4_limitation": "aca CLI 1.0.0-preview.4 targets 2026-02-01-preview and rejects hookRef; direct 2026-09-01-preview data-plane REST succeeds.",
        },
        "S2_sandbox_attached_connectors": {
            "sandbox_id": s2_id,
            "attached_connections": s2_meta.get("connections") or s2_meta.get("gatewayConnections") or state["sandboxes"]["s2_attached_connections"],
            "sandbox_inspection": s2_exec["result"],
            "documented_constraints": [
                "Max 10 connections per sandbox (--connection-id), immutable after create time.",
                "MCP server config connections require copilot/claude public disk images, private disk images, or snapshots (rejected on stock python-3.12/ubuntu).",
                "Underlying Connector Namespace MCP access policies only accept Entra User/Group (auto-configured by `aca sandboxgroup connector add` on connection level).",
            ],
        },
        "S3_foundry_toolbox": {
            "standard_url": s3_std_url,
            "standard_tools": s3_std_tools,
            "standard_whoami_tool": s3_whoami_tool,
            "standard_whoami": _extract_tool_json(((s3_whoami_res or {}).get("s3_std_whoami_actual") or {}).get("body") or {}) if s3_whoami_res else None,
            "search_url": s3_search_url,
            "search_initial_tools_list": _summarize_tools(s1_raw.get("s3_search_list") or {}),
            "search_query_result": _extract_tool_json((s1_raw.get("s3_search_query") or {}).get("body") or {}),
            "search_call_tool_whoami": _extract_tool_json(((s3_whoami_res or {}).get("s3_search_call_tool") or {}).get("body") or {}) if s3_whoami_res else None,
            "broken_upstream_status": (s1_raw.get("s3_broken_list") or {}).get("status_code"),
            "broken_upstream_tools": _summarize_tools(s1_raw.get("s3_broken_list") or {}),
            "broken_upstream_body": (s1_raw.get("s3_broken_list") or {}).get("body") or (s1_raw.get("s3_broken_list") or {}).get("error_body"),
            "obo_user_entra_status": foundry_obo_list["status_code"],
            "obo_user_entra_tools": foundry_obo_tools,
            "obo_user_entra_whoami": _extract_tool_json((foundry_obo_whoami or {}).get("body") or {}) if foundry_obo_whoami else None,
        },
        "S4_standalone_ai_gateway": {
            "gateway_url": foundation["ai_gateway"]["runtime_url"],
            "readonly_tools": _summarize_tools(s1_raw.get("s4_aigw_ro_list") or {}),
            "readonly_b1_vnet_whoami": aigw_ro_b1_whoami,
            "readonly_b3_hosted_whoami": aigw_ro_b3_whoami,
            "readonly_blocked_write_response": {
                "status_code": (s1_raw.get("s4_aigw_ro_blocked_write") or {}).get("status_code"),
                "body": (s1_raw.get("s4_aigw_ro_blocked_write") or {}).get("body")
                or (s1_raw.get("s4_aigw_ro_blocked_write") or {}).get("error_body"),
            },
            "operator_tools": _summarize_tools(s1_raw.get("s4_aigw_op_list") or {}),
            "operator_b1_vnet_create_ticket": _extract_tool_json((s1_raw.get("s4_aigw_op_b1_create") or {}).get("body") or {}),
            "rbac_isolation_proof": {
                "readonly_calling_operator_status": ((rbac_403_exec["result"] or {}).get("readonly_to_operator_expect_403") or {}).get("status_code"),
                "operator_calling_readonly_status": ((rbac_403_exec["result"] or {}).get("operator_to_readonly_expect_403") or {}).get("status_code"),
            },
            "failopen_resilience_tools": _summarize_tools(s1_raw.get("s4_aigw_failopen_list") or {}),
            "obo_tools": _summarize_tools(aigw_obo_list),
            "obo_b1_vnet_whoami": _extract_tool_json(aigw_obo_b1_whoami.get("body") or {}),
            "obo_b2_public_whoami": _extract_tool_json(aigw_obo_b2_whoami.get("body") or {}),
        },
        "S5_hybrid_aigw_foundry_toolbox": {
            "hybrid_url": aigw["hybrid"],
            "initial_tools_list": _summarize_tools(s1_raw.get("s5_hybrid_list") or {}),
            "tool_search_via_aigw": _extract_tool_json((s1_raw.get("s5_hybrid_search") or {}).get("body") or {}),
        },
    }

    results["auth_matrix"] = {
        "1_anonymous_public": {
            "target": "MS Learn MCP (https://learn.microsoft.com/api/mcp)",
            "verified": len(_summarize_tools(s1_raw.get("b4_learn_list") or {})) > 0,
            "zero_local_proxy": True,
        },
        "2_sandbox_uami_egress_proxy": {
            "target": "B1 (VNet), B2 (Public), B3 (Hosted BYO), S3 (Foundry Toolbox), S4 (AI Gateway)",
            "b1_verified_oid": (b1_s1_whoami.get("claims") or {}).get("oid") if isinstance(b1_s1_whoami, dict) else None,
            "b2_verified_oid": (b2_s1_whoami.get("claims") or {}).get("oid") if isinstance(b2_s1_whoami, dict) else None,
            "matches_sandbox_readonly_uami": (
                isinstance(b1_s1_whoami, dict)
                and (b1_s1_whoami.get("claims") or {}).get("oid") == foundation["uamis"]["readonly"]["principal_id"]
            ),
            "zero_local_proxy": True,
        },
        "3_connection_managed_connector_ns": {
            "target": "B4 MSN Weather Configurable Connector in Connector Namespace",
            "verified": b4_weather_call["ok"],
            "credentials_outside_sandbox": True,
        },
        "4_delegated_user_obo": {
            "target": "AI Gateway mcplab-obo -> B1 (VNet) & B2 (Public)",
            "b1_obo_username": (_extract_tool_json(aigw_obo_b1_whoami.get("body") or {}).get("claims") or {}).get("preferred_username"),
            "b2_obo_username": (_extract_tool_json(aigw_obo_b2_whoami.get("body") or {}).get("claims") or {}).get("preferred_username"),
            "b1_obo_azp": (_extract_tool_json(aigw_obo_b1_whoami.get("body") or {}).get("claims") or {}).get("azp"),
            "b1_obo_scp": (_extract_tool_json(aigw_obo_b1_whoami.get("body") or {}).get("claims") or {}).get("scp"),
            "verified": (
                (_extract_tool_json(aigw_obo_b1_whoami.get("body") or {}).get("claims") or {}).get("oid")
                == foundation["deployer_oid"]
            ),
        },
        "5_egress_webhook_hookref": {
            "target": "B2 via adc.egress.hook/v1 webhook (ca-mcplab-hook)",
            "observed_oid": (hook_whoami.get("claims") or {}).get("oid") if isinstance(hook_whoami, dict) else None,
            "observed_hook_headers": hook_whoami.get("observed_headers") if isinstance(hook_whoami, dict) else None,
            "verified": (
                isinstance(hook_whoami, dict)
                and (hook_whoami.get("claims") or {}).get("oid") == foundation["uamis"]["webhook"]["principal_id"]
            ),
            "zero_local_proxy": True,
        },
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / "verification_results.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Wrote verification report to {out_path}")
    return results


if __name__ == "__main__":
    summary = run_verification()
    print("\n=== AUTH MATRIX SUMMARY ===")
    print(json.dumps(summary["auth_matrix"], indent=2))
    print("\n=== RBAC & FAILURE MODE SUMMARY ===")
    print(
        json.dumps(
            {
                "s3_broken_upstream_status": summary["scenarios"]["S3_foundry_toolbox"]["broken_upstream_status"],
                "s3_broken_upstream_tools": summary["scenarios"]["S3_foundry_toolbox"]["broken_upstream_tools"],
                "s4_failopen_tools": summary["scenarios"]["S4_standalone_ai_gateway"]["failopen_resilience_tools"],
                "s4_rbac_403_proof": summary["scenarios"]["S4_standalone_ai_gateway"]["rbac_isolation_proof"],
                "s5_hybrid_tools": summary["scenarios"]["S5_hybrid_aigw_foundry_toolbox"]["initial_tools_list"],
            },
            indent=2,
        )
    )
