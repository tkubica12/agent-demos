from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import httpx
from azure.containerapps.sandbox import SandboxGroupClient, SandboxVolume
from azure.identity import AzureCliCredential

from scripts.sandbox_services import (
    DISK_IMAGE_AUDIENCE, prepare_disk_image, require_always_running, require_private_endpoint,
    require_service_health,
)
from scripts.simulator_channel import simulator_environment
from scripts.simulator_upgrade import (
    CONFIG_PATH, FILE_STORAGE_PATH, RELEASE_SERVICE, RELEASES, apply_release, release_environment, write_config,
)


VOLUME = "simulator-data"


def save(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def group_client(binding: dict, credential: AzureCliCredential) -> SandboxGroupClient:
    return SandboxGroupClient(
        binding["management_endpoint"], credential,
        subscription_id=binding["subscription_id"], resource_group=binding["resource_group_name"],
        sandbox_group=binding["name"], audience=DISK_IMAGE_AUDIENCE, read_timeout=1800,
    )


def deploy_host(config: dict, binding: dict, platform: dict, image: dict, state_path: Path) -> dict:
    labels = {"app": "autopilots-on-azure", "environment": config["environment"], "service": "simulator"}
    fingerprint = hashlib.sha256(image["image"].encode()).hexdigest()[:32]
    with AzureCliCredential(subscription=binding["subscription_id"], process_timeout=150) as credential:
        with group_client(binding, credential) as group:
            disk = prepare_disk_image(
                group, role="simulator", image=image["image"], source=image["source"],
                acr_name=platform["acr_name"], subscription_id=binding["subscription_id"],
                identity_client_id=binding["identity_client_id"],
                vnet_connection_name=binding.get("vnet_connection_name", ""),
            )
            volumes = {volume.name: volume for volume in group.list_volumes()}
            if VOLUME not in volumes:
                group.create_volume(VOLUME, type="DataDisk", size="5Gi", labels=labels)
            elif volumes[VOLUME].type != "DataDisk" or any(
                volumes[VOLUME].labels.get(key) != value for key, value in labels.items()
            ):
                raise ValueError("The simulator Data Disk has unexpected ownership or type.")
            existing = list(group._dp_get(group._group_path + "/sandboxes"))
            for item in existing:
                item_labels = item.get("labels", {})
                if (any(item_labels.get(key) != labels[key] for key in ("app", "environment"))
                        or item_labels.get("service") not in {"simulator", RELEASE_SERVICE}):
                    raise ValueError("Refusing to replace an unowned simulator Sandbox.")
            for item in existing:
                if item["labels"]["service"] == RELEASE_SERVICE:
                    group.get_sandbox_client(item["id"]).begin_delete(polling_timeout=600).result()
            existing = [item for item in existing if item["labels"]["service"] == "simulator"]
            if len(existing) > 1:
                raise ValueError("Multiple simulator writers exist; inspect before continuing.")
            current = existing[0] if existing else None
            application_directory = (
                "" if current is None or current["labels"].get("image") == fingerprint
                else f"{RELEASES}/{fingerprint}"
            )
            if current is None:
                if binding.get("private_network_enabled") and not binding.get("vnet_connection_name"):
                    raise ValueError("A private simulator requires its own native VNet connection.")
                for _ in range(90):
                    if not group.get_volume(VOLUME).is_attached:
                        break
                    time.sleep(2)
                else:
                    raise TimeoutError("Simulator Data Disk did not detach.")
                body = {
                    "sourcesRef": {"diskImage": {"id": disk}},
                    "resources": {"cpu": "1000m", "memory": "2048Mi", "disk": "10Gi"},
                    "lifecycle": {
                        "autoSuspendPolicy": {"enabled": False, "mode": "Disk"},
                        "autoDeletePolicy": {"enabled": False},
                    },
                    "labels": {**labels, "image": fingerprint},
                    "environment": {
                        "AZURE_CLIENT_ID": binding["identity_client_id"], "PYTHONUNBUFFERED": "1",
                        "AUTOPILOTS_SERVICE_CONFIG": CONFIG_PATH, "TSIM_DATA_DIRECTORY": "/mnt/tsim",
                    },
                    "entrypoint": ["/app/.venv/bin/python", "-m", "backend.container_start", "simulator"],
                    "cmd": [],
                    "volumes": [SandboxVolume(VOLUME, "/mnt/tsim")._to_dict()],
                    "ports": [{"port": 8000, "protocol": "Http", "activationMode": "OnDemand",
                               "auth": {"anonymous": True}}],
                    "skipEgressProxy": False,
                }
                if binding.get("vnet_connection_name"):
                    body["customerVnetConnectionName"] = binding["vnet_connection_name"]
                current = group._dp_put(group._group_path + "/sandboxes", body)
            sandbox = group.get_sandbox_client(current["id"])
            sandbox.ensure_running(timeout=600)
            release = {
                "release": fingerprint, "file_storage_path": FILE_STORAGE_PATH,
                "application_directory": application_directory,
            }
            apply_release(group, sandbox, current["id"], binding=binding, labels=labels, disk=disk,
                          image=image["image"], release=release)
            url = next((port.url for port in sandbox.get().ports if port.port == 8000), "")
            if not url.startswith("https://"):
                raise RuntimeError("Simulator did not publish an HTTPS endpoint.")
            require_private_endpoint(url, binding)
            lifecycle = require_always_running(group, current["id"])
            result = {**binding, **image, **release, "sandbox_id": current["id"], "disk_image_id": disk,
                      "url": url.rstrip("/"), "lifecycle": lifecycle}
            save(state_path, result)
            return result


def configure_host(config: dict, binding: dict, identities: dict, agents: list[dict]) -> None:
    environment = {**simulator_environment(config, binding, identities, agents), **release_environment(binding)}
    with AzureCliCredential(subscription=binding["subscription_id"], process_timeout=150) as credential:
        with group_client(binding, credential) as group:
            sandbox = group.get_sandbox_client(binding["sandbox_id"])
            sandbox.ensure_running(timeout=600)
            write_config(sandbox, environment)
            require_service_health(sandbox, 8000, binding.get("release", ""), health_path="/api/health")


def wait_health(origin: str, path: str = "/health") -> dict:
    deadline = time.monotonic() + 300
    detail = ""
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        while time.monotonic() < deadline:
            try:
                response = client.get(origin.rstrip("/") + path)
                if response.status_code == 200:
                    return response.json()
                detail = f"HTTP {response.status_code}"
                if response.status_code not in {502, 503, 504}:
                    raise RuntimeError(f"Health failed: {origin}{path}: {detail}")
            except httpx.TransportError as error:
                detail = str(error)
            time.sleep(3)
    raise TimeoutError(f"Health did not become ready: {origin}{path}: {detail}")
