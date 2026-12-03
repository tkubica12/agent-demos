# MCP Architecture Lab

A practical comparison of Azure MCP architectures for **Hermes** and **Autopilots on Azure** running in **Azure Container Apps (ACA) Sandboxes** — deployed live in `swedencentral` and verified with real Entra identities, real VNet isolation, and **zero local auth proxy inside the agent microVM**.

- **Interactive Guide (Read + Slides + One-Pager)**: [standalone HTML](report/comparison.standalone.html) | [editable source](report/comparison.html)
- **PDF Deliverables**: [Executive One-Pager PDF](report/one-pager.pdf) | [Full Guide PDF](report/comparison.pdf)
- **Live Verification Evidence**: [`results/verification_results.json`](results/verification_results.json)
- **Zero-Proxy Hermes Config**: [`docs/hermes-zero-proxy-config.yaml`](docs/hermes-zero-proxy-config.yaml)

![MCP Architecture Lab topology](docs/assets/architecture-overview.svg)

---

## Key Decision Summary

| Use Case | Recommended Architecture | Why |
|---|---|---|
| **Personal Hermes** (single user) | **S1 — ACA Sandbox Egress Proxy** + Connector Namespace for personal SaaS | Zero local proxy, zero extra gateway cost, direct VNet + public reachability, native Hermes `tool_search`. |
| **Enterprise Autopilots on Azure** | **S4 — Standalone Azure AI Gateway** + ACA Egress Proxy (`managedIdentityRef` + `hookRef` webhook) | Reaches private VNet backends (`snet-aigw`), enforces per-role RBAC (`403`), supports passwordless OBO, survives partial outages (`failOpen`), and plugs into Agent 365 (`Agents > Tools`). |
| **Thin non-Hermes clients** | **S3 / S5 — Foundry Toolbox** (optionally behind AI Gateway) | Provides server-side BM25 `tool_search` when the client cannot do progressive disclosure itself. |

---

## Core Comparison (S1–S5)

All five topologies were tested live against the same four shared backends: **B1** (Private VNet FastMCP on ACA Express, blocked from internet), **B2** (Public FastMCP on ACA Express), **B3** (Hosted BYO Container `mcp-container` in Connector Namespace), and **B4** (MSN Weather Configurable Connector + anonymous Microsoft Learn MCP).

| Criterion | S1: ACA Egress Proxy | S2: Attached Connectors (`--connection-id`) | S3: Foundry Toolbox | S4: Standalone AI Gateway | S5: Hybrid (AIGW → Toolbox) |
|---|---|---|---|---|---|
| **Zero local proxy in Hermes** | Yes (`managedIdentityRef` / `hookRef`) | Yes (platform-injected) | Yes (via S1 egress) | Yes (via S1 egress) | Yes (via S1 egress) |
| **Private VNet backend (B1)** | **Yes** (`snet-sandbox`) | No | Complex (BYO VNet cap. host; loses Work IQ) | **Yes** (`snet-aigw`) | Only behind AIGW |
| **Single federated MCP URL** | No (client holds N URLs) | No (max 10, create-time immutable) | **Yes** (versioned) | **Yes** (namespaced + allow/block list) | Yes (2 hops) |
| **Role-based RBAC isolation** | Backend-only | Per connector | Coarse (project-wide `Foundry User`) | **Granular per MCP profile (verified `403`)** | Granular on AIGW |
| **Single-upstream outage** | Isolated per server | Isolated per server | **Fail-closed (`-32007`, 0 tools)** | **Configurable `failOpen` (`partial: true`)** | Inherits Toolbox fail-closed |
| **Delegated User OBO** | Via `hookRef` only | Connection owner | `UserEntraToken` (Foundry audience) | **Native passwordless Entra OBO (FIC)** | Complex (2 hops) |
| **Agent Identity / Agent User** | **Yes via `hookRef` webhook** | No (MI gets `403` on MCP policy) | Limited | **Yes (`hookRef` + AIGW)** | Yes (`hookRef` + AIGW) |
| **Progressive `tool_search`** | Native Hermes `tool_search` | Native client | Server-side BM25 (`toolbox_search`) | Native Hermes `tool_search` | Server-side BM25 via AIGW |
| **Agent 365 governance** | No | Partial | Foundry guardrails | **Full (`Agents > Tools` w/ static allowList)** | Full on AIGW |
| **Simplicity & cost** | Simplest ($0 extra) | Easy start, rigid lifecycle | Medium | High control ($0 under 10k req/mo) | Highest complexity |

---

## Visual Walkthrough (Live Azure Portals)

### 1. ACA Sandboxes: Zero Local Proxy (S1 & S2)

Instead of running a loopback auth proxy inside Hermes, ACA Sandbox Egress Proxy intercepts outbound HTTPS traffic outside the microVM (`Traffic Inspection: Full`, `Default Action: Deny`), injects Entra UAMI tokens via `managedIdentityRef`, and blocks unlisted destinations (`example.com` → HTTP `403`).

![ACA Sandboxes group overview showing 3 sandboxes and 2 attached connectors](docs/assets/sandboxes-overview.png)
*Sandbox group `mcplab-sbg-5syx`: S1 (`s1-egress`), S1-Hook (`s1-hook`), and S2 (`s2-attached`) alongside 2 registered connectors.*

![ACA Sandbox Egress Policy configured with Full traffic inspection, Deny default action, Allow and Transform rules](docs/assets/sandboxes-egress-policy.png)
*S1 Egress Policy: `Traffic Inspection: Full`, `Default Action: Deny`, `Allow` for anonymous MS Learn, and `Transform` (`managedIdentityRef`) rules for private VNet B1 and public B2.*

- **S2 (`--connection-id`) tradeoff**: Automatically writes `/root/.copilot/mcp-config.json` inside `copilot`/`claude` sandboxes, making setup effortless—but caps attachments at **10 connectors**, locks them at **create time**, and does not support stock `python-3.12`/`ubuntu` disks.
- **Externalized `hookRef` (`adc.egress.hook/v1`)**: When `managedIdentityRef` is not enough (for example, two-step Entra Agent Identity / Agent User FIC exchange), a `hookRef` rule delegates token minting to an external HTTPS webhook outside the sandbox. *(Note: `aca 1.0.0-preview.4` rejects `hookRef` client-side; applying via data-plane REST `api-version=2026-09-01-preview` works cleanly.)*

---

### 2. Standalone Azure AI Gateway: Enterprise Federation & Governance (S4 & S5)

Standalone Azure AI Gateway (`Microsoft.ApiManagement/aigateways@2026-11-01`) connects directly to our VNet (`properties.backend.subnet.id` → `snet-aigw`) so it can federate private VNet B1 alongside public B2, Hosted BYO B3, and Microsoft Learn behind role-specific MCP endpoints—all in the free tier under 10,000 requests/month.

![Standalone Azure AI Gateway listing all five federated MCP servers](docs/assets/aigateway-mcp-servers.png)
*All 5 live MCP servers in `mcplab-aigw-5syx`: `mcplab-readonly`, `mcplab-operator`, `mcplab-obo`, `mcplab-failopen`, and `mcplab-hybrid-toolbox`.*

![AI Gateway read-only federated MCP server overview showing single active endpoint](docs/assets/aigateway-federated-overview.png)
*Single active federated endpoint URL for `mcplab-readonly`.*

![AI Gateway federated backends and tool curation showing 10 allowed tools and 3 blocked write tools](docs/assets/aigateway-tool-curation.png)
*Backends and explicit tool curation on `mcplab-readonly`: **Allowed tools (10)** vs **Blocked tools (3)** (`b1_create_ticket`, `b2_create_ticket`, `b3_create_ticket`).*

What S4 proved live:
- **Strict RBAC isolation**: `id-mcplab-readonly` gets HTTP `403` on `mcplab-operator`; `id-mcplab-operator` gets HTTP `403` on `mcplab-readonly`. Calling a blocked write tool returns HTTP `400` (`-32602 Unknown tool`).
- **Outage resilience (`failOpen`)**: `mcplab-failopen` returned HTTP `200`, `partial: true` in `_meta`, and all 4 healthy tools even with an unreachable optional backend.
- **Passwordless Entra OBO**: `mcplab-obo` forwarded real signed-in user identity (`admin@tomasonline.net`, `scp: user_impersonation`) all the way into private VNet B1 with zero client secrets.
- **Agent 365 (`Agents > Tools`)**: Governs AI Gateway MCP servers centrally; tool-level blocking requires a static `allowList` (as configured on `mcplab-readonly`).

---

### 3. Microsoft Foundry Toolbox: Server-Side BM25 Search (S3)

Foundry Toolbox aggregates MCP servers behind one versioned project endpoint (`mcplab-project`) and adds server-side BM25 progressive disclosure (`toolbox_search` → `tool_search` + `call_tool`).

![Microsoft Foundry project Toolboxes showing mcplab-standard, mcplab-search, mcplab-obo, and mcplab-broken](docs/assets/foundry-toolboxes.png)
*Four live toolboxes in `mcplab-project` (v5): standard listing, BM25 `toolbox_search`, `UserEntraToken` OBO, and single-upstream failure test.*

Key findings for Hermes:
- **Avoid double-wrapping**: Do not enable both Hermes native `tools.tool_search` and Foundry `toolbox_search` at the same time.
- **Fail-closed on partial outages**: Adding one unreachable upstream (`mcplab-broken`) caused the entire `tools/list` call to fail with JSON-RPC `-32007` (**0 tools returned**), directly contrasting with AI Gateway's `failOpen`.
- **VNet tradeoff**: Private VNet Toolbox requires a project capability host + Standard Agent BYO VNet, where built-in Work IQ is not supported.

---

### 4. Connector Namespace: Hosted BYO Container & Managed Connectors (B3 & B4)

Connector Namespaces (`connectors.azure.com`) host both curated/configurable SaaS connectors (B4 `msnweather`) and custom container images (`HostedMcpServer`, `hostedMcpServerId: mcp-container`) without managing compute.

![Connector Namespaces MCP Connectors showing Hosted BYO Container mcp-container and MSN Weather connector](docs/assets/connectors-mcp-list.png)
*Live MCP connectors in Connector Namespace: custom BYO FastMCP container (`mcp-container`) and curated MSN Weather connector.*

Preview limitations observed live:
- **5-namespace quota per subscription**: Share namespaces per platform/environment rather than per agent.
- **No VNet support & public pull required**: Hosted BYO images must currently be publicly pullable (`anonymousPullEnabled: true` on ACR) and cannot sit inside a private VNet.
- **Managed Identity rejected (`403`)**: Entra User tokens succeed (`200`), while app-only Managed Identity tokens receive `403` even when placed in an Entra Security Group granted in Access Policies.
- **Edge token replacement**: Connector Namespace terminates inbound Entra OAuth at the edge and forwards a platform token to the container.

---

## Verified Authentication Matrix (`whoami()` Proofs)

Every authentication pattern was verified live by calling `whoami()` on the target FastMCP backend and checking the decoded JWT claims:

![Empirical whoami identity matrix across all 5 authentication flows](docs/assets/auth-claims-flow.svg)

| # | Auth Flow | Mechanism | Verified Backend Observation | Local Proxy? |
|---|---|---|---|---|
| **1** | **Anonymous / Public 1P** | ACA Egress `Allow` rule | MS Learn returns 3 docs tools (`200`); unlisted hosts blocked (`403`) | None |
| **2** | **Sandbox UAMI** | ACA Egress `managedIdentityRef` (no `/.default`) | Private VNet B1 & Public B2 verify v2 JWT (`oid = id-mcplab-readonly`) | None |
| **3** | **Connection-Managed** | Connector Namespace stored connection / S2 | MSN Weather live call succeeds; credentials stay outside sandbox | None |
| **4** | **Delegated User OBO** | AI Gateway `entraOnBehalfOf` (FIC, `https://ai.gateway.azure.com/Data.All`) | Private VNet B1 verifies `admin@tomasonline.net` (`scp: user_impersonation`) | None |
| **5** | **Agent Identity / Hook** | ACA Egress `hookRef` → `adc.egress.hook/v1` webhook | B2 verifies external broker UAMI (`oid = id-mcplab-webhook ≠ sandbox`) + hook headers | None |

---

## Quick Start & Cleanup

Prerequisites: Azure CLI signed into subscription `tokubica` (`swedencentral`), `uv`, `terraform >= 1.9`, and `aca` CLI.

```powershell
# Run unit tests
cd mcp-architecture-lab
uv run pytest -v

# Deploy Layer 1 (Foundation), build images, deploy Layer 2 (Workloads)
cd terraform\foundation && terraform init && terraform apply
cd ..\.. && uv run python -m scripts.build_and_push
cd terraform\workloads && terraform init && terraform apply

# Configure B3 Hosted BYO, B4 MSN Weather, S3 Toolboxes, and S1/S2 Sandboxes
cd ..\.. && uv run python -m scripts.setup_connectors_and_toolboxes

# Run live functional verification across S1–S5 and all 5 auth flows
uv run python -m scripts.verify
```

**Cleanup** (does not run automatically; removes `rg-mcp-arch-lab`, Entra lab apps/groups, and only `mcplab-*` child configs):

```powershell
uv run python -m scripts.cleanup --yes
```
