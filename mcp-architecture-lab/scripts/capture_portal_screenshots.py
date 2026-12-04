"""Interactive helper to capture real Azure UI screenshots into docs/assets/.

Unattended browser sessions cannot approve Microsoft Entra SSO prompts automatically.
Run this script interactively when signed into Azure in Microsoft Edge / Chrome, or
open the printed URLs manually and save PNGs into docs/assets/.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from scripts.config import LAB_ROOT, load_live_state

TERRAFORM_BIN = shutil.which("terraform") or "terraform"


def _tf_outputs(layer: str) -> dict:
    res = subprocess.run(
        [TERRAFORM_BIN, "output", "-json"],
        cwd=LAB_ROOT / "terraform" / layer,
        check=True,
        capture_output=True,
        text=True,
    )
    return {k: v["value"] for k, v in json.loads(res.stdout).items()}


def portal_urls() -> dict[str, str]:
    f = _tf_outputs("foundation")
    state = load_live_state()
    sub = f["subscription_id"]
    rg = f["resource_group_name"]
    sbg = f["sandbox_group"]["name"]
    s1_id = state.get("sandboxes", {}).get("s1_egress_id", "")
    conn_ns_id = f["connector_namespace"]["id"]
    conn_parts = conn_ns_id.split("/")
    conn_rg = conn_parts[4]
    conn_name = conn_parts[-1]

    return {
        "connectors-hosted-byo.png": f"https://connectors.azure.com/{sub}/{conn_rg}/{conn_name}/mcp-connectors",
        "aigateway-federated-mcp.png": f"https://ai.gateway.azure.com/gateways/{sub}/{rg}/{f['ai_gateway']['name']}/tool-servers",
        "foundry-toolbox.png": f"https://ai.azure.com/?tid={f['tenant_id']}",
        "sandboxes-egress-policy.png": f"https://sandboxes.azure.com/sandbox-groups/{sub}/{rg}/{sbg}/sandboxes/{s1_id}",
    }


if __name__ == "__main__":
    print("Direct deep links to live MCP Architecture Lab portals (save PNGs into docs/assets/):")
    for filename, url in portal_urls().items():
        print(f"  {filename:30s} -> {url}")
