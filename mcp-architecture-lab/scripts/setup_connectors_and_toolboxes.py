"""Imperative Step 2: Configure Connector Namespace B4, Entra Caller Group, Foundry Toolboxes (S3), and ACA Sandboxes (S1/S2)."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

from scripts.config import LAB_ROOT, load_live_state, save_live_state
from scripts.egress_policy import build_s1_egress_policy, dump_policy_yaml

AZ_BIN = shutil.which("az") or "az"
ACA_BIN = shutil.which("aca") or "aca"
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


def _az_token(resource: str) -> str:
    res = subprocess.run(
        [AZ_BIN, "account", "get-access-token", "--resource", resource, "--query", "accessToken", "-o", "tsv"],
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


def _az_rest(method: str, url: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    cmd = [AZ_BIN, "rest", "--method", method, "--url", url]
    tmp_path: Path | None = None
    try:
        if body is not None:
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
                json.dump(body, fh)
                tmp_path = Path(fh.name)
            cmd.extend(["--body", f"@{tmp_path}"])
        res = subprocess.run(cmd, check=True, capture_output=True, text=True)
        return json.loads(res.stdout) if res.stdout.strip() else {}
    finally:
        if tmp_path and tmp_path.exists():
            tmp_path.unlink()


def ensure_connector_caller_group(foundation: dict[str, Any]) -> str:
    """Create/reuse an Entra security group for Connector Namespace MCP Access Policies (MI + User)."""
    group_name = f"mcplab-connector-callers-{foundation['suffix']}"
    existing = subprocess.run(
        [AZ_BIN, "ad", "group", "list", "--display-name", group_name, "--query", "[0].id", "-o", "tsv"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    if existing:
        group_id = existing
    else:
        group_id = subprocess.run(
            [
                AZ_BIN,
                "ad",
                "group",
                "create",
                "--display-name",
                group_name,
                "--mail-nickname",
                group_name,
                "--query",
                "id",
                "-o",
                "tsv",
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        print(f"Created Entra security group {group_name}: {group_id}")

    member_ids = [
        foundation["deployer_oid"],
        foundation["uamis"]["readonly"]["principal_id"],
        foundation["uamis"]["operator"]["principal_id"],
        foundation["uamis"]["aigw"]["principal_id"],
    ]
    for member_id in member_ids:
        subprocess.run(
            [AZ_BIN, "ad", "group", "member", "add", "--group", group_id, "--member-id", member_id],
            check=False,
            capture_output=True,
            text=True,
        )
    return group_id


def add_connector_access_policies(
    *,
    conn_ns_id: str,
    mcp_name: str,
    location: str,
    tenant_id: str,
    deployer_oid: str,
    group_id: str,
) -> None:
    """Grant both User and Security Group access policies on a Connector Namespace MCP server."""
    for principal_oid, principal_type in [(deployer_oid, "User"), (group_id, "Group")]:
        url = (
            f"https://management.azure.com{conn_ns_id}/mcpServerConfigs/{mcp_name}"
            f"/accessPolicies/{principal_oid}?api-version=2026-05-01-preview"
        )
        _az_rest(
            "PUT",
            url,
            {
                "location": location,
                "properties": {
                    "principal": {
                        "type": "ActiveDirectory",
                        "identity": {"objectId": principal_oid, "tenantId": tenant_id},
                    },
                    "principalType": principal_type,
                },
            },
        )


def setup_b3_hosted_byo_mcp(foundation: dict[str, Any], group_id: str) -> dict[str, str]:
    """Create B3 Hosted BYO Container MCP (mcp-container) in Connector Namespace."""
    conn_ns_id = foundation["connector_namespace"]["id"]
    location = foundation["location"]
    suffix = foundation["suffix"]
    mcp_name = f"mcplab-b3-hosted-byo-{suffix}"
    image = f"{foundation['acr_login_server']}/mcp-server:latest"

    mcp_url = f"https://management.azure.com{conn_ns_id}/mcpServerConfigs/{mcp_name}?api-version=2026-05-01-preview"
    mcp_res = _az_rest(
        "PUT",
        mcp_url,
        {
            "kind": "HostedMcpServer",
            "properties": {
                "description": "MCP Architecture Lab B3 Hosted BYO Container MCP (FastMCP whoami + tickets)",
                "hostedMcpServer": {
                    "hostedMcpServerId": "mcp-container",
                    "configuration": {
                        "MCP_SERVER_LABEL": "b3-connector-hosted-byo",
                        "MCP_AUTH_MODE": "connector_hosted",
                        "AZURE_TENANT_ID": foundation["tenant_id"],
                        "BACKEND_CLIENT_ID": foundation["mcp_backend_app"]["client_id"],
                    },
                    "containerImage": {
                        "image": image,
                        "endpoint": {"route": "/mcp", "port": 8000},
                    },
                },
            },
        },
    )

    add_connector_access_policies(
        conn_ns_id=conn_ns_id,
        mcp_name=mcp_name,
        location=location,
        tenant_id=foundation["tenant_id"],
        deployer_oid=foundation["deployer_oid"],
        group_id=group_id,
    )

    endpoint_url = mcp_res.get("properties", {}).get("mcpEndpointUrl", "")
    print(f"Created B3 Hosted BYO MCP: {mcp_name} -> {endpoint_url}")
    return {
        "mcp_name": mcp_name,
        "mcp_resource_id": f"{conn_ns_id}/mcpServerConfigs/{mcp_name}",
        "mcp_endpoint_url": endpoint_url,
        "image": image,
    }


def _apply_egress_policy_rest(
    *,
    subscription_id: str,
    resource_group: str,
    sandbox_group: str,
    region: str,
    sandbox_id: str,
    policy: dict[str, Any],
) -> str:
    """Apply an egress policy via the 2026-09-01-preview data-plane API (supports hookRef)."""
    tok = _az_token("https://management.azuredevcompute.io")
    url = (
        f"https://management.{region}.azuredevcompute.io"
        f"/subscriptions/{subscription_id}/resourceGroups/{resource_group}"
        f"/sandboxGroups/{sandbox_group}/sandboxes/{sandbox_id}/egresspolicy"
        f"?api-version=2026-09-01-preview"
    )
    resp = httpx.post(
        url,
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
        json=policy,
        timeout=30.0,
    )
    if resp.status_code < 300:
        return f"applied-rest-2026-09-01-preview ({resp.status_code})"
    return f"error: {resp.status_code} {resp.text[:300]}"


def setup_b4_msnweather_connector(foundation: dict[str, Any], group_id: str) -> dict[str, str]:
    """Create B4 Managed/Configurable Connector (MSN Weather) in Connector Namespace."""
    conn_ns_id = foundation["connector_namespace"]["id"]
    location = foundation["location"]
    suffix = foundation["suffix"]
    conn_name = f"mcplab-msnweather-{suffix}"
    mcp_name = f"mcplab-msnweather-mcp-{suffix}"

    conn_url = f"https://management.azure.com{conn_ns_id}/connections/{conn_name}?api-version=2026-05-01-preview"
    _az_rest(
        "PUT",
        conn_url,
        {
            "location": location,
            "properties": {
                "displayName": "MCP Lab MSN Weather",
                "connectorName": "msnweather",
                "customParameterValues": {},
            },
        },
    )

    mcp_url = f"https://management.azure.com{conn_ns_id}/mcpServerConfigs/{mcp_name}?api-version=2026-05-01-preview"
    mcp_res = _az_rest(
        "PUT",
        mcp_url,
        {
            "properties": {
                "description": "MCP Architecture Lab B4 Configurable Connector (MSN Weather, curated 2 read operations).",
                "connectors": [
                    {
                        "name": "msnweather",
                        "displayName": "MSN Weather",
                        "connectionName": conn_name,
                        "operations": [
                            {
                                "name": "CurrentWeather",
                                "displayName": "Get current weather",
                                "description": "Get the current weather for a location.",
                                "userParameters": [],
                                "agentParameters": [
                                    {
                                        "name": "Location",
                                        "schema": {
                                            "type": "string",
                                            "required": True,
                                            "description": "City, zip code, or coordinates (e.g., Prague).",
                                        },
                                    },
                                    {
                                        "name": "units",
                                        "schema": {
                                            "type": "string",
                                            "required": True,
                                            "enum": ["Imperial", "Metric"],
                                            "description": "Temperature units.",
                                        },
                                    },
                                ],
                            },
                            {
                                "name": "TodaysForecast",
                                "displayName": "Get forecast for today",
                                "description": "Get today's weather forecast for a location.",
                                "userParameters": [],
                                "agentParameters": [
                                    {
                                        "name": "Location",
                                        "schema": {
                                            "type": "string",
                                            "required": True,
                                            "description": "City, zip code, or coordinates (e.g., Prague).",
                                        },
                                    },
                                    {
                                        "name": "units",
                                        "schema": {
                                            "type": "string",
                                            "required": True,
                                            "enum": ["Imperial", "Metric"],
                                            "description": "Temperature units.",
                                        },
                                    },
                                ],
                            },
                        ],
                    }
                ],
            }
        },
    )

    add_connector_access_policies(
        conn_ns_id=conn_ns_id,
        mcp_name=mcp_name,
        location=location,
        tenant_id=foundation["tenant_id"],
        deployer_oid=foundation["deployer_oid"],
        group_id=group_id,
    )

    endpoint_url = mcp_res.get("properties", {}).get("mcpEndpointUrl", "")
    print(f"Created B4 MSN Weather MCP: {mcp_name} -> {endpoint_url}")
    return {
        "connection_name": conn_name,
        "mcp_name": mcp_name,
        "mcp_resource_id": f"{conn_ns_id}/mcpServerConfigs/{mcp_name}",
        "mcp_endpoint_url": endpoint_url,
    }


def _create_foundry_connection(
    *,
    project_id: str,
    name: str,
    target: str,
    auth_type: str,
    audience: str | None = None,
) -> None:
    """Create a Foundry project RemoteTool connection via ARM."""
    url = f"https://management.azure.com{project_id}/connections/{name}?api-version=2025-06-01"
    props: dict[str, Any] = {
        "category": "RemoteTool",
        "target": target,
        "authType": auth_type,
        "isSharedToAll": True,
        "metadata": {"type": "custom_MCP"},
    }
    if audience:
        props["audience"] = audience
    _az_rest("PUT", url, {"properties": props})


def setup_s3_foundry_toolboxes(
    foundation: dict[str, Any],
    workloads: dict[str, Any],
    b3_url: str | None = None,
    b4_weather_url: str | None = None,
) -> dict[str, Any]:
    """Create Foundry project connections + S3 Toolboxes (standard, toolbox_search, broken-upstream)."""
    project_id = foundation["foundry"]["project_id"]
    project_endpoint = foundation["foundry"]["project_endpoint"]
    b2_url = workloads["b2_public_mcp_url"]
    backend_aud = foundation["mcp_backend_app"]["identifier_uri"]

    # Connections for B2 (ProjectManagedIdentity + UserEntraToken OBO!), MS Learn (None), optional B3/B4
    _create_foundry_connection(
        project_id=project_id,
        name="mcplab-b2-mi",
        target=b2_url,
        auth_type="ProjectManagedIdentity",
        audience=backend_aud,
    )
    _create_foundry_connection(
        project_id=project_id,
        name="mcplab-b2-user-entra",
        target=b2_url,
        auth_type="UserEntraToken",
        audience=backend_aud,
    )
    _create_foundry_connection(
        project_id=project_id,
        name="mcplab-ms-learn",
        target="https://learn.microsoft.com/api/mcp",
        auth_type="None",
    )
    if b3_url:
        _create_foundry_connection(
            project_id=project_id,
            name="mcplab-b3-hosted",
            target=b3_url,
            auth_type="UserEntraToken",
            audience="https://apihub.azure.com",
        )
    if b4_weather_url:
        _create_foundry_connection(
            project_id=project_id,
            name="mcplab-b4-weather",
            target=b4_weather_url,
            auth_type="UserEntraToken",
            audience="https://apihub.azure.com",
        )

    token = _az_token("https://ai.azure.com")
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    base_tools: list[dict[str, Any]] = [
        {
            "type": "mcp",
            "server_label": "b2_public",
            "server_url": b2_url,
            "require_approval": "never",
            "project_connection_id": "mcplab-b2-mi",
        },
        {
            "type": "mcp",
            "server_label": "ms_learn",
            "server_url": "https://learn.microsoft.com/api/mcp",
            "require_approval": "never",
            "project_connection_id": "mcplab-ms-learn",
        },
    ]

    obo_tools: list[dict[str, Any]] = [
        {
            "type": "mcp",
            "server_label": "b2_obo",
            "server_url": b2_url,
            "require_approval": "never",
            "project_connection_id": "mcplab-b2-user-entra",
        },
    ]
    if b3_url:
        obo_tools.append(
            {
                "type": "mcp",
                "server_label": "b3_hosted",
                "server_url": b3_url,
                "require_approval": "never",
                "project_connection_id": "mcplab-b3-hosted",
            }
        )
    if b4_weather_url:
        obo_tools.append(
            {
                "type": "mcp",
                "server_label": "b4_weather",
                "server_url": b4_weather_url,
                "require_approval": "never",
                "project_connection_id": "mcplab-b4-weather",
            }
        )

    broken_tools = list(base_tools) + [
        {
            "type": "mcp",
            "server_label": "broken_upstream",
            "server_url": "https://unreachable-backend.invalid/mcp",
            "require_approval": "never",
        }
    ]

    specs = {
        "mcplab-standard": {
            "description": "S3 Foundry Toolbox (standard tools/list) aggregating B2 Public MCP (Project MI) and MS Learn.",
            "tools": base_tools,
        },
        "mcplab-search": {
            "description": "S3 Foundry Toolbox with toolbox_search (BM25 tool_search + call_tool progressive disclosure).",
            "tools": [{"type": "toolbox_search"}] + base_tools,
        },
        "mcplab-obo": {
            "description": "S3 Foundry Toolbox with UserEntraToken passthrough to B2, B3 Hosted MCP, and B4 Weather.",
            "tools": obo_tools,
        },
        "mcplab-broken": {
            "description": "S3 Foundry Toolbox failure-mode test: one unreachable upstream MCP alongside healthy B2 + MS Learn.",
            "tools": broken_tools,
        },
    }

    created: dict[str, Any] = {}
    with httpx.Client(timeout=30.0) as client:
        for name, spec in specs.items():
            resp = client.post(
                f"{project_endpoint}/toolboxes/{name}/versions?api-version=v1",
                headers=headers,
                json=spec,
            )
            if resp.status_code not in (200, 201):
                print(f"WARNING: Foundry toolbox {name} creation returned {resp.status_code}: {resp.text}")
                created[name] = {"error": f"{resp.status_code}: {resp.text}"}
                continue
            data = resp.json()
            version = data.get("version", "1")
            # Promote version to default so stable /mcp URL always resolves
            client.patch(
                f"{project_endpoint}/toolboxes/{name}?api-version=v1",
                headers=headers,
                json={"default_version": version},
            )
            mcp_url = f"{project_endpoint}/toolboxes/{name}/versions/{version}/mcp?api-version=v1"
            created[name] = {
                "name": name,
                "version": version,
                "mcp_url": mcp_url,
                "default_mcp_url": f"{project_endpoint}/toolboxes/{name}/mcp?api-version=v1",
            }
            print(f"Created Foundry Toolbox {name} v{version}: {mcp_url}")

    return created


def _aca(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = [ACA_BIN, *args]
    return subprocess.run(cmd, check=check, capture_output=True, text=True)


def setup_aca_sandboxes(
    foundation: dict[str, Any],
    workloads: dict[str, Any],
    b3_info: dict[str, str] | None,
    b4_info: dict[str, str],
) -> dict[str, Any]:
    """Create S1 (Egress Policy + VNet + HookRef) and S2 (--connection-id attached connector) ACA Sandboxes."""
    sub = foundation["subscription_id"]
    rg = foundation["resource_group_name"]
    sbg = foundation["sandbox_group"]["name"]
    vnet_conn = foundation["sandbox_group"]["vnet_connection"]
    region = foundation["location"]
    ro_uami_id = foundation["uamis"]["readonly"]["id"]
    op_uami_id = foundation["uamis"]["operator"]["id"]

    # List existing sandboxes via REST (2026-09-01-preview handles hookRef rules that aca CLI 1.0.0-preview.4 rejects)
    dp_tok = _az_token("https://management.azuredevcompute.io")
    list_url = (
        f"https://management.{region}.azuredevcompute.io"
        f"/subscriptions/{sub}/resourceGroups/{rg}/sandboxGroups/{sbg}/sandboxes"
        f"?api-version=2026-09-01-preview"
    )
    list_resp = httpx.get(list_url, headers={"Authorization": f"Bearer {dp_tok}"}, timeout=20.0)
    list_resp.raise_for_status()
    raw_list = list_resp.json()
    existing_sandboxes = raw_list if isinstance(raw_list, list) else raw_list.get("value", [])
    by_label = {}
    for s in existing_sandboxes:
        role = (s.get("labels") or {}).get("mcplab-scenario")
        if role:
            by_label[role] = s["id"]

    def _find_by_label(label_val: str) -> str:
        res_list = _aca(
            "sandbox", "list", "-s", sub, "-g", rg, "--group", sbg, "--region", region,
            "-l", f"mcplab-scenario={label_val}", "-o", "json",
        )
        items = json.loads(res_list.stdout) if res_list.stdout.strip() else []
        if not items:
            raise RuntimeError(f"Sandbox with label mcplab-scenario={label_val} was not found after creation.")
        return items[0]["id"]

    # S1 Sandbox: python-3.12 with VNet connection + Full default-Deny egress policy
    if "s1-egress" in by_label:
        s1_id = by_label["s1-egress"]
        print(f"Reusing existing S1 sandbox: {s1_id}")
    else:
        _aca(
            "sandbox",
            "create",
            "-s",
            sub,
            "-g",
            rg,
            "--group",
            sbg,
            "--region",
            region,
            "--disk",
            "python-3.12",
            "--cpu",
            "1000m",
            "--memory",
            "2Gi",
            "--customer-vnet-connection-name",
            vnet_conn,
            "--egress-default",
            "Deny",
            "--traffic-inspection",
            "Full",
            "-l",
            "mcplab-scenario=s1-egress",
        )
        s1_id = _find_by_label("s1-egress")
        print(f"Created S1 sandbox (VNet + Egress Proxy): {s1_id}")

    policy_uami = build_s1_egress_policy(
        readonly_uami_id=ro_uami_id,
        operator_uami_id=op_uami_id,
        backend_resource=foundation["mcp_backend_app"]["identifier_uri"],
        b1_private_url=workloads["b1_private_mcp_url"],
        b2_public_url=workloads["b2_public_mcp_url"],
        b3_hosted_url=(b3_info or {}).get("mcp_endpoint_url"),
        foundry_host=foundation["foundry"]["host"],
        aigw_host=foundation["ai_gateway"]["default_hostname"],
        webhook_endpoint=workloads["egress_webhook_url"],
        use_hook_for_b2=False,
    )
    policy_path = LAB_ROOT / "results" / "s1_egress_policy.yaml"
    policy_path.parent.mkdir(parents=True, exist_ok=True)
    policy_path.write_text(dump_policy_yaml(policy_uami), encoding="utf-8")
    _aca(
        "sandbox",
        "egress",
        "apply",
        "-s",
        sub,
        "-g",
        rg,
        "--group",
        sbg,
        "--region",
        region,
        "--id",
        s1_id,
        "--file",
        str(policy_path),
    )
    print(f"Applied S1 UAMI egress policy to {s1_id}")

    # S1-Hook Sandbox: identical but uses hookRef (adc.egress.hook/v1) for B2!
    if "s1-hook" in by_label:
        s1_hook_id = by_label["s1-hook"]
        print(f"Reusing existing S1-hook sandbox: {s1_hook_id}")
    else:
        _aca(
            "sandbox",
            "create",
            "-s",
            sub,
            "-g",
            rg,
            "--group",
            sbg,
            "--region",
            region,
            "--disk",
            "python-3.12",
            "--cpu",
            "1000m",
            "--memory",
            "2Gi",
            "--egress-default",
            "Deny",
            "--traffic-inspection",
            "Full",
            "-l",
            "mcplab-scenario=s1-hook",
        )
        s1_hook_id = _find_by_label("s1-hook")
        print(f"Created S1-hook sandbox (adc.egress.hook/v1): {s1_hook_id}")

    policy_hook = build_s1_egress_policy(
        readonly_uami_id=ro_uami_id,
        operator_uami_id=op_uami_id,
        backend_resource=foundation["mcp_backend_app"]["identifier_uri"],
        b1_private_url=workloads["b1_private_mcp_url"],
        b2_public_url=workloads["b2_public_mcp_url"],
        b3_hosted_url=(b3_info or {}).get("mcp_endpoint_url"),
        foundry_host=foundation["foundry"]["host"],
        aigw_host=foundation["ai_gateway"]["default_hostname"],
        webhook_endpoint=workloads["egress_webhook_url"],
        use_hook_for_b2=True,
    )
    hook_policy_path = LAB_ROOT / "results" / "s1_hook_egress_policy.yaml"
    hook_policy_path.write_text(dump_policy_yaml(policy_hook), encoding="utf-8")
    hook_apply_status = _apply_egress_policy_rest(
        subscription_id=sub,
        resource_group=rg,
        sandbox_group=sbg,
        region=region,
        sandbox_id=s1_hook_id,
        policy=policy_hook,
    )
    print(f"S1-hook egress apply result: {hook_apply_status}")

    # S2 Sandbox: Attach Connector Namespace MCP(s) at Sandbox Group + Sandbox level (--connection-id)
    attach_ids = [b4_info["mcp_resource_id"]]
    if b3_info and b3_info.get("mcp_resource_id"):
        attach_ids.append(b3_info["mcp_resource_id"])

    for conn_id in attach_ids:
        add_res = _aca(
            "sandboxgroup",
            "connector",
            "add",
            "-s",
            sub,
            "-g",
            rg,
            "--group",
            sbg,
            "--connection-id",
            conn_id,
            "--authorization",
            ro_uami_id,
            check=False,
        )
        print(f"sandboxgroup connector add {conn_id.split('/')[-1]}: rc={add_res.returncode} {add_res.stderr.strip()}")

    s2_status = "reused"
    if "s2-attached" in by_label:
        s2_id = by_label["s2-attached"]
        print(f"Reusing existing S2 sandbox: {s2_id}")
    else:
        cmd = [
            "sandbox",
            "create",
            "-s",
            sub,
            "-g",
            rg,
            "--group",
            sbg,
            "--region",
            region,
            "--disk",
            "copilot",
            "--cpu",
            "1000m",
            "--memory",
            "2Gi",
            "-l",
            "mcplab-scenario=s2-attached",
            "-o",
            "json",
        ]
        for conn_id in attach_ids:
            cmd.extend(["--connection-id", conn_id])
        s2_res = _aca(*cmd, check=False)
        if s2_res.returncode == 0:
            s2_id = _find_by_label("s2-attached")
            s2_status = "created"
            print(f"Created S2 sandbox (--connection-id): {s2_id}")
        else:
            s2_id = ""
            s2_status = f"error: {s2_res.stderr.strip()}"
            print(f"WARNING: S2 sandbox create failed: {s2_status}")

    return {
        "s1_egress_id": s1_id,
        "s1_hook_id": s1_hook_id,
        "s1_hook_apply_status": hook_apply_status,
        "s2_attached_id": s2_id,
        "s2_attached_status": s2_status,
        "s2_attached_connections": attach_ids,
    }


def main() -> None:
    foundation = _tf_outputs("foundation")
    workloads = _tf_outputs("workloads")
    state = load_live_state()

    group_id = ensure_connector_caller_group(foundation)
    b3_info = setup_b3_hosted_byo_mcp(foundation, group_id)
    b4_info = setup_b4_msnweather_connector(foundation, group_id)

    toolboxes = setup_s3_foundry_toolboxes(
        foundation,
        workloads,
        b3_url=b3_info.get("mcp_endpoint_url"),
        b4_weather_url=b4_info.get("mcp_endpoint_url"),
    )
    sandboxes = setup_aca_sandboxes(foundation, workloads, b3_info, b4_info)

    state.update(
        {
            "connector_caller_group_id": group_id,
            "b3_hosted_mcp": b3_info,
            "b4_msnweather": b4_info,
            "s3_toolboxes": toolboxes,
            "sandboxes": sandboxes,
        }
    )
    save_live_state(state)
    print("Saved live_state.json successfully.")


if __name__ == "__main__":
    main()
