# MCP Architecture Lab

Practical deployment, live functional verification, and decision guide comparing Azure MCP architectures for **Hermes / Autopilots on Azure** running in **Azure Container Apps (ACA) Sandboxes** — with **zero local loopback auth proxy** inside the agent microVM.

- **Comparison Report (HTML + Slides + PDF)**: [standalone HTML](report/comparison.standalone.html) | [PDF](report/comparison.pdf) | [editable source](report/comparison.html)
- **Live Verification Evidence**: [`results/verification_results.json`](results/verification_results.json) (captured live in `swedencentral`, subscription `tokubica`, `rg-mcp-arch-lab`, 2026-12-03)
- **Zero-Proxy Hermes Config**: [`docs/hermes-zero-proxy-config.yaml`](docs/hermes-zero-proxy-config.yaml)

![MCP Architecture Lab topology](docs/assets/architecture-overview.svg)

## What this lab proves

1. **Zero local proxy inside Hermes is real across all 5 topologies (S1–S5)**: ACA Sandbox Egress Proxy (`trafficInspection: Full`, `defaultAction: Deny`) injects Entra Bearer tokens outside the microVM via `managedIdentityRef` (for direct VNet MCP, public MCP, Foundry Toolbox, and Standalone AI Gateway) or delegates multi-step token minting (Agent Identity / Agent User FIC) to an external `adc.egress.hook/v1` webhook (`hookRef`).
2. **All 5 authentication flows verified empirically via `whoami()` JWT claims**: Anonymous public (MS Learn), Sandbox UAMI (`managedIdentityRef`), Connection-managed Connector Namespace, Passwordless Delegated User OBO (`entraOnBehalfOf` via Federated Identity Credential, zero client secrets), and externalized `adc.egress.hook/v1` webhook.
3. **Hard enterprise contrasts proven live (no mocks, no micro-benchmarking)**:
   - **VNet traversal**: Both S1 (`snet-sandbox`) and S4 Standalone AI Gateway (`snet-aigw`) reach Private ACA Express B1 (`publicNetworkAccess: Disabled`, blocked from public internet).
   - **RBAC role isolation**: Standalone AI Gateway enforces scoped `AI Gateway Tools User` RBAC (`mcplab-readonly` vs. `mcplab-operator`) with verified HTTP `403` cross-denial and HTTP `400` (`-32602 Unknown tool`) for blocked writes.
   - **Upstream failure resilience**: Foundry Toolbox fails closed on a single broken upstream (`-32007`, **0 tools** returned), while Standalone AI Gateway with `mode: failOpen` returns HTTP `200`, `partial: true` in `_meta`, and **all healthy tools**.
   - **Connector Namespace Hosted BYO Container (`mcp-container`) preview reality**: Deploys a custom container cleanly on Microsoft-managed ACA compute, but hits a **5-namespace per-subscription quota**, requires a **publicly pullable image** (`anonymousPullEnabled: true`), has **no VNet support**, replaces the inbound token at the gateway edge, and returns **HTTP 403 for Managed Identity tokens** even via Entra Security Group Access Policies (Entra User tokens succeed with HTTP `200`).
   - **ACA Egress Webhook (`hookRef`) CLI caveat**: `aca 1.0.0-preview.4` targets `2026-02-01-preview` and rejects `hookRef` client-side; calling the live data-plane REST API at `api-version=2026-09-01-preview` (audience `https://management.azuredevcompute.io`) succeeds cleanly.

## Architecture & Shared Backends (B1–B4)

| Backend | Hosting | Visibility | Auth | Tools |
|---|---|---|---|---|
| **B1** | ACA Express (`mcplab-priv-*`) | Private VNet only (`publicNetworkAccess: Disabled`, PE + Private DNS) | Entra v1/v2 JWT (`api://<backend-app>`) | `whoami`, `list_tickets`, `get_ticket`, `create_ticket` |
| **B2** | ACA Express (`mcplab-pub-*`) | Public HTTPS | Entra v1/v2 JWT (`api://<backend-app>`) | `whoami`, `list_tickets`, `get_ticket`, `create_ticket` |
| **B3** | Connector Namespace `HostedMcpServer` (`mcp-container`) | Public HTTPS (`connectors.azure.com`) | Inbound Entra OAuth (`https://apihub.azure.com`) + Access Policy | Same container image (`whoami`, tickets) |
| **B4** | Connector Namespace Configurable (`msnweather`) + 1P Public (MS Learn) | Public HTTPS | Stored connection / Anonymous | `CurrentWeather`, `TodaysForecast` / MS Learn docs |

## Functional Comparison (S1–S5)

| Capability | S1: Direct + Egress Proxy | S2: Attached Connectors (`--connection-id`) | S3: Foundry Toolbox | S4: Standalone AI Gateway | S5: Hybrid (AIGW → Toolbox) |
|---|---|---|---|---|---|
| **Zero local proxy in Hermes** | Yes (`managedIdentityRef` / `hookRef`) | Yes (platform-injected) | Yes (via S1 egress) | Yes (via S1 egress) | Yes (via S1 egress) |
| **Private VNet backend (B1)** | Yes (`snet-sandbox`) | No (Connector NS preview has no VNet) | Complex (requires BYO VNet capability host; loses Work IQ) | Yes (`snet-aigw`) | Only for backends behind AIGW |
| **Single federated MCP URL** | No (client holds N URLs) | No (max 10 URLs at create time) | Yes (versioned) | Yes (namespaced + allowList/blockList) | Yes (2-hop) |
| **Scoped RBAC (readonly vs. operator)** | Backend-only | Per-connector | Coarse (`Foundry User` project-wide) | Granular per MCP profile (verified `403`) | Granular on AIGW edge |
| **Single-upstream failure** | Isolated per server | Isolated per server | **Fail-closed (`-32007`, 0 tools)** | **Configurable `failOpen` (`partial: true`)** | Inherits Toolbox fail-closed inside |
| **Delegated User OBO** | Via `hookRef` only | Connection owner / OAuth | `UserEntraToken` (requires Foundry audience) | **Native passwordless Entra OBO (FIC)** | Complex (2 hops) |
| **Agent Identity / Agent User** | Yes via `hookRef` (`adc.egress.hook/v1`) | No (MI returns `403` on MCP Access Policy) | Limited | Yes (`hookRef` + AIGW) | Yes (`hookRef` + AIGW) |
| **Progressive `tool_search`** | Native Hermes `tools.tool_search` | Native client | Server-side BM25 (`toolbox_search`) | Native Hermes `tools.tool_search` | Server-side BM25 fronted by AIGW |
| **Agent 365 governance** | No | Partial | Foundry guardrails | **Full (`Agents > Tools` w/ static `allowList`)** | Full on AIGW edge |
| **Simplicity & cost** | Simplest ($0 extra) | Easy start, immutable 10-conn cap | Medium (Foundry project bound) | High control ($0 under 10k req/mo) | Highest complexity |

![Empirical whoami identity matrix](docs/assets/auth-claims-flow.svg)

## Decision Guide

- **Personal Hermes (single user)**: Choose **S1 (ACA Sandbox Egress Proxy)** with `defaultAction: Deny`, `trafficInspection: Full`, `managedIdentityRef`, and native Hermes `tools.tool_search`. Add Connector Namespace connectors (S2 or direct) for personal SaaS OAuth integrations. Zero local proxy, zero extra gateway cost.
- **Enterprise Autopilots on Azure**: Choose **S4 (Standalone Azure AI Gateway `Microsoft.ApiManagement/aigateways@2026-11-01`)** with VNet backend subnet (`snet-aigw`), role-separated Federated MCP profiles (`readonly` vs. `operator`), passwordless Entra OBO where user delegation is required, static `allowList` for Agent 365 (`Agents > Tools`), and ACA Egress Proxy (`managedIdentityRef`, plus `hookRef` webhook for Agent Identity / Agent User FIC).
- **When to choose S3 / S5 (Foundry Toolbox)**: Only when serving thin non-Hermes clients that lack native `tool_search`, or when already standardized on Foundry Hosted Agents without VNet/Work IQ conflicts. Avoid enabling both Hermes `tool_search` and Foundry `toolbox_search` simultaneously.

## Prerequisites

- Azure CLI signed into subscription **`tokubica`** (`673af34d-6b28-41dc-bc7b-f507418045e6`) in region **`swedencentral`**
- `uv`, `terraform` (`>= 1.9`), and `aca` CLI (`1.0.0-preview.4+`)
- Note on Connector Namespace quota: Azure enforces a **5 Connector Namespaces per subscription** limit. `terraform/foundation/variables.tf` exposes `existing_connector_namespace_id` to safely reuse an existing empty namespace when the quota is full without disturbing other demos.

## Run, Deploy, and Validate

```powershell
# 1. Run unit tests
cd mcp-architecture-lab
uv run pytest -v

# 2. Deploy Layer 1: Foundation (VNet, Private/Public ACA Express, ACR, Entra OBO apps, Foundry, AI Gateway, Sandbox Group)
cd terraform\foundation
terraform init
terraform apply

# 3. Build & push shared FastMCP and Egress Webhook container images via ACR Tasks
cd ..\..
uv run python -m scripts.build_and_push

# 4. Deploy Layer 2: Workloads (B1 Private MCP, B2 Public MCP, Egress Webhook, AI Gateway Federated MCP + RBAC)
cd terraform\workloads
terraform init
terraform apply

# 5. Configure B3 Hosted BYO MCP, B4 MSN Weather, S3 Foundry Toolboxes, and S1/S1-Hook/S2 ACA Sandboxes
cd ..\..
uv run python -m scripts.setup_connectors_and_toolboxes

# 6. Wire B3 + S5 Hybrid Foundry Toolbox into AI Gateway (optional second apply)
$st = Get-Content results\live_state.json | ConvertFrom-Json
cd terraform\workloads
terraform apply -var="b3_hosted_mcp_url=$($st.b3_hosted_mcp.mcp_endpoint_url)" -var="s3_foundry_toolbox_url=$($st.s3_toolboxes.'mcplab-search'.default_mcp_url)"

# 7. Run live functional verification across S1-S5 and all 5 auth flows
cd ..\..
uv run python -m scripts.verify
```

## Portal UI Deep Links & Screenshots

Run `uv run python -m scripts.capture_portal_screenshots` to print direct deep links to the live deployed resources in:
- **Connector Namespace** (`connectors.azure.com`): Hosted BYO Container `mcplab-b3-hosted-byo-*` and Configurable `mcplab-msnweather-mcp-*`
- **Standalone AI Gateway** (`ai.gateway.azure.com`): Federated MCP servers `mcplab-readonly`, `mcplab-operator`, `mcplab-obo`, `mcplab-failopen`, `mcplab-hybrid-toolbox`
- **Microsoft Foundry** (`ai.azure.com`): Toolboxes `mcplab-standard`, `mcplab-search`, `mcplab-obo`, `mcplab-broken`
- **ACA Sandboxes** (`sandboxes.azure.com`): Sandbox Group `mcplab-sbg-*`, Egress Policy `managedIdentityRef` & Egress Decisions

*(Note: Unattended Autopilot sessions cannot approve interactive browser origin prompts, so `docs/assets/` ships vector topology/auth-proof diagrams plus the rendered report preview; live portal PNGs can be saved into `docs/assets/` directly from those deep links while the lab remains deployed.)*

## Cleanup

Resources are intentionally left running after verification so you can inspect the live portals and run `scripts.verify`. When ready to tear everything down cleanly (removing `rg-mcp-arch-lab`, Entra apps/groups, and only `mcplab-*` child configs inside any reused Connector Namespace):

```powershell
uv run python -m scripts.cleanup --yes
```
