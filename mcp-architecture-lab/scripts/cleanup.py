"""Automated cleanup script for MCP Architecture Lab.

Does NOT run automatically after deployment/verification. Run explicitly when you are ready
to tear down the live Azure resources:

    uv run python -m scripts.cleanup --yes
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys

from scripts.config import LAB_ROOT, LIVE_STATE_PATH, load_live_state

AZ_BIN = shutil.which("az") or "az"
ACA_BIN = shutil.which("aca") or "aca"
TERRAFORM_BIN = shutil.which("terraform") or "terraform"


def _tf_outputs(layer: str) -> dict:
    layer_dir = LAB_ROOT / "terraform" / layer
    if not (layer_dir / "terraform.tfstate").exists():
        return {}
    res = subprocess.run(
        [TERRAFORM_BIN, "output", "-json"],
        cwd=layer_dir,
        check=False,
        capture_output=True,
        text=True,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return {}
    return {k: v["value"] for k, v in json.loads(res.stdout).items()}


def cleanup() -> None:
    foundation = _tf_outputs("foundation")
    state = load_live_state()

    # 1. Delete ACA Sandboxes inside the lab sandbox group
    if foundation and state.get("sandboxes"):
        sub = foundation["subscription_id"]
        rg = foundation["resource_group_name"]
        sbg = foundation["sandbox_group"]["name"]
        region = foundation["location"]
        for key in ("s1_egress_id", "s1_hook_id", "s2_attached_id"):
            sid = state["sandboxes"].get(key)
            if sid:
                print(f"Deleting ACA Sandbox {key} ({sid}) ...")
                subprocess.run(
                    [ACA_BIN, "sandbox", "delete", "-s", sub, "-g", rg, "--group", sbg, "--region", region, "--id", sid, "--yes"],
                    check=False,
                )

    # 2. Delete ONLY our mcplab-* child resources inside the shared/reused Connector Namespace
    if foundation:
        conn_ns_id = foundation["connector_namespace"]["id"]
        b3 = (state.get("b3_hosted_mcp") or {}).get("mcp_name")
        b4_mcp = (state.get("b4_msnweather") or {}).get("mcp_name")
        b4_conn = (state.get("b4_msnweather") or {}).get("connection_name")
        for mcp_name in filter(None, [b3, b4_mcp]):
            print(f"Deleting Connector Namespace MCP config {mcp_name} ...")
            subprocess.run(
                [
                    AZ_BIN,
                    "rest",
                    "--method",
                    "DELETE",
                    "--url",
                    f"https://management.azure.com{conn_ns_id}/mcpServerConfigs/{mcp_name}?api-version=2026-05-01-preview",
                ],
                check=False,
            )
        if b4_conn:
            print(f"Deleting Connector Namespace connection {b4_conn} ...")
            subprocess.run(
                [
                    AZ_BIN,
                    "rest",
                    "--method",
                    "DELETE",
                    "--url",
                    f"https://management.azure.com{conn_ns_id}/connections/{b4_conn}?api-version=2026-05-01-preview",
                ],
                check=False,
            )

    # 3. Delete Entra Security Group created for Connector Namespace callers
    group_id = state.get("connector_caller_group_id")
    if group_id:
        print(f"Deleting Entra security group {group_id} ...")
        subprocess.run([AZ_BIN, "ad", "group", "delete", "--group", group_id], check=False)

    # 4. Destroy Terraform workloads layer, then foundation layer
    for layer in ("workloads", "foundation"):
        layer_dir = LAB_ROOT / "terraform" / layer
        if (layer_dir / "terraform.tfstate").exists():
            print(f"Destroying Terraform layer: {layer} ...")
            subprocess.run(
                [TERRAFORM_BIN, "destroy", "-auto-approve", "-input=false"],
                cwd=layer_dir,
                check=True,
            )

    if LIVE_STATE_PATH.exists():
        LIVE_STATE_PATH.unlink()
    print("MCP Architecture Lab cleanup complete.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Tear down MCP Architecture Lab resources.")
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm destruction of rg-mcp-arch-lab, Entra apps/groups, and mcplab-* connector configs.",
    )
    args = parser.parse_args()
    if not args.yes:
        print("Refusing to destroy live resources without --yes.")
        sys.exit(2)
    cleanup()


if __name__ == "__main__":
    main()
