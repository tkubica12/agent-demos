"""Imperative Step 1: Build and push lab container images to ACR using az acr build."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from scripts.config import LAB_ROOT

AZ_BIN = shutil.which("az") or "az"
TERRAFORM_BIN = shutil.which("terraform") or "terraform"


def _terraform_outputs(layer: str) -> dict:
    layer_dir = LAB_ROOT / "terraform" / layer
    result = subprocess.run(
        [TERRAFORM_BIN, "output", "-json"],
        cwd=layer_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    raw = json.loads(result.stdout)
    return {k: v["value"] for k, v in raw.items()}


def build_and_push() -> None:
    foundation = _terraform_outputs("foundation")
    acr_name = foundation["acr_name"]
    rg_name = foundation["resource_group_name"]

    images = [
        ("mcp-server:latest", LAB_ROOT / "mcp_server" / "Dockerfile"),
        ("egress-webhook:latest", LAB_ROOT / "egress_webhook" / "Dockerfile"),
    ]
    for image_tag, dockerfile in images:
        print(f"Building {image_tag} in ACR {acr_name} using {dockerfile.relative_to(LAB_ROOT)} ...")
        cmd = [
            AZ_BIN,
            "acr",
            "build",
            "--registry",
            acr_name,
            "--resource-group",
            rg_name,
            "--image",
            image_tag,
            "--file",
            str(dockerfile),
            "--no-logs",
            str(LAB_ROOT),
            "--only-show-errors",
        ]
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        subprocess.run(cmd, check=True, env=env)
        print(f"Built {acr_name}.azurecr.io/{image_tag}")


if __name__ == "__main__":
    try:
        build_and_push()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
