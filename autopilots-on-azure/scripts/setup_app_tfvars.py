from __future__ import annotations

import argparse
import base64
import json
import re
import secrets
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.tf_helpers import APPS_DIR, REPO_ROOT, output, write_tfvars


def random_token() -> str:
    return secrets.token_urlsafe(48)


def load_or_create_collective_approval_identity(path: Path) -> dict[str, str]:
    if path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or set(payload) != {"privateKey", "publicKey"}:
            raise ValueError(f"{path} contains an invalid Collective Learning approval identity.")
        return payload
    private_key = Ed25519PrivateKey.generate()
    payload = {
        "privateKey": base64.b64encode(
            private_key.private_bytes(
                encoding=serialization.Encoding.Raw,
                format=serialization.PrivateFormat.Raw,
                encryption_algorithm=serialization.NoEncryption(),
            )
        ).decode("ascii"),
        "publicKey": base64.b64encode(
            private_key.public_key().public_bytes(
                encoding=serialization.Encoding.Raw,
                format=serialization.PublicFormat.Raw,
            )
        ).decode("ascii"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def load_agent365_auth(runtime: str, state_name: str = "") -> dict[str, str]:
    generated_path = REPO_ROOT / ".local" / (state_name or runtime) / "agent365" / "a365.generated.config.json"
    if not generated_path.exists():
        return {}
    generated = json.loads(generated_path.read_text(encoding="utf-8"))
    client_id = str(generated.get("agentBlueprintId", "")).strip()
    if not client_id:
        return {}
    return {"client_id": client_id}


def runtime_workspace(runtime: str, state_name: str = "") -> Path:
    return REPO_ROOT / ".local" / (state_name or runtime) / "apps"


def runtime_app_tfvars_path(runtime: str, state_name: str = "") -> Path:
    return runtime_workspace(runtime, state_name) / "generated.app.auto.tfvars.json"


def runtime_outputs_path(runtime: str, state_name: str = "") -> Path:
    return runtime_workspace(runtime, state_name) / "terraform-outputs.json"


def existing_app_tfvars(runtime: str, state_name: str = "") -> dict[str, Any]:
    path = runtime_app_tfvars_path(runtime, state_name)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def resolve_deployer_principal_id(previous: dict[str, Any], requested: str = "") -> str:
    value = requested or str(previous.get("deployer_principal_id") or "")
    if not value and previous:
        raise ValueError(
            "Existing Worker has no pinned deployer_principal_id. Supply "
            "--deployer-principal-id with the original principal from its Terraform "
            "role assignments; do not substitute the current login."
        )
    if not value:
        value = output(["az", "ad", "signed-in-user", "show", "--query", "id", "-o", "tsv"])
    return str(uuid.UUID(value))


def build_tfvars(
    *,
    runtime: str,
    autopilot_name: str,
    previous: dict[str, Any],
    deployer_principal_id: str = "",
    worker_owner_id: str = "",
    chat_client_ids: str = "",
    chat_service_urls: str = "",
    simulator_channel_client_id: str = "",
    simulator_service_url: str = "",
    api_server_key: str = "",
    runtime_image: str = "",
    runtime_disk_source_image: str = "",
    runtime_disk_image_name: str = "",
    agent365_client_id: str = "",
    agent365_tenant_id: str = "",
    role_blueprint: str = "",
    role_blueprint_source: str = "",
    role_blueprint_path: str = "",
    role_source_root: str = "",
    role_release: str = "",
    role_release_commit: str = "",
    assignment_scope: str = "",
    user_scheduling_enabled: bool | None = None,
    user_scheduling_max_concurrent_calls: int | None = None,
    user_scheduling_max_delivery_count: int | None = None,
    user_scheduling_lock_renewal_seconds: int | None = None,
    servicebus_dream_enabled: bool | None = None,
    servicebus_dream_cron_expression: str = "",
    scheduled_learning_focus: str = "",
    scheduled_learning_max_records: int | None = None,
    scheduled_learning_retry_limit: int | None = None,
    scheduled_learning_retry_backoff_seconds: int | None = None,
    collective_approval_private_key: str = "",
    collective_approval_public_key: str = "",
) -> dict[str, Any]:
    tfvars: dict[str, Any] = dict(previous)
    tfvars.pop("scheduled_learning_prepare_packet", None)
    if deployer_principal_id:
        tfvars["deployer_principal_id"] = str(uuid.UUID(deployer_principal_id))
    if worker_owner_id:
        tfvars["worker_owner_id"] = str(uuid.UUID(worker_owner_id))
    if chat_client_ids:
        tfvars["chat_client_ids"] = ",".join(str(uuid.UUID(item.strip())) for item in chat_client_ids.split(","))
    if chat_service_urls:
        urls = [item.strip().rstrip("/") for item in chat_service_urls.split(",")]
        if not all(url.startswith("https://") for url in urls):
            raise ValueError("Chat service URLs must use HTTPS.")
        tfvars["chat_service_urls"] = ",".join(urls)
    if simulator_channel_client_id:
        tfvars["simulator_channel_client_id"] = str(uuid.UUID(simulator_channel_client_id.strip()))
    if simulator_service_url:
        url = simulator_service_url.strip().rstrip("/")
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.path
            or parsed.query
            or parsed.fragment
            or parsed.username
            or parsed.password
            or "\\" in url
        ):
            raise ValueError("Simulator service URL must be an HTTPS origin without a path or credentials.")
        tfvars["simulator_url"] = url
    tfvars.update(
        {
            "autopilot_name": autopilot_name,
            "agent_runtime": runtime,
            "user_scheduling_enabled": (
                user_scheduling_enabled
                if user_scheduling_enabled is not None
                else bool(previous.get("user_scheduling_enabled", False))
            ),
            "user_scheduling_max_concurrent_calls": (
                user_scheduling_max_concurrent_calls
                if user_scheduling_max_concurrent_calls is not None
                else int(previous.get("user_scheduling_max_concurrent_calls", 1))
            ),
            "user_scheduling_max_delivery_count": (
                user_scheduling_max_delivery_count
                if user_scheduling_max_delivery_count is not None
                else int(previous.get("user_scheduling_max_delivery_count", 5))
            ),
            "user_scheduling_lock_renewal_seconds": (
                user_scheduling_lock_renewal_seconds
                if user_scheduling_lock_renewal_seconds is not None
                else int(previous.get("user_scheduling_lock_renewal_seconds", 1_800))
            ),
            "servicebus_dream_enabled": (
                servicebus_dream_enabled
                if servicebus_dream_enabled is not None
                else bool(previous.get("servicebus_dream_enabled", False))
            ),
            "servicebus_dream_cron_expression": (
                servicebus_dream_cron_expression
                or previous.get(
                    "servicebus_dream_cron_expression",
                    "0 2 * * *",
                )
            ),
            "scheduled_learning_focus": (
                scheduled_learning_focus
                or previous.get(
                    "scheduled_learning_focus",
                    "Review recent meaningful work for reusable, privacy-safe Role Skill improvements.",
                )
            ),
            "scheduled_learning_max_records": (
                scheduled_learning_max_records
                if scheduled_learning_max_records is not None
                else int(previous.get("scheduled_learning_max_records", 3))
            ),
            "scheduled_learning_retry_limit": (
                scheduled_learning_retry_limit
                if scheduled_learning_retry_limit is not None
                else int(previous.get("scheduled_learning_retry_limit", 3))
            ),
            "scheduled_learning_retry_backoff_seconds": (
                scheduled_learning_retry_backoff_seconds
                if scheduled_learning_retry_backoff_seconds is not None
                else int(previous.get("scheduled_learning_retry_backoff_seconds", 30))
            ),
        }
    )
    existing_api_server_key = previous.get("api_server_key") or ""
    tfvars["api_server_key"] = api_server_key or existing_api_server_key or random_token()
    tfvars["previous_api_server_key"] = (
        existing_api_server_key
        if api_server_key and existing_api_server_key and api_server_key != existing_api_server_key
        else ""
    )
    tfvars["runtime_disk_image_name"] = runtime_disk_image_name or previous.get("runtime_disk_image_name", "hermes-api-server-image")
    tfvars["collective_learning_approval_private_key"] = (
        collective_approval_private_key or previous.get("collective_learning_approval_private_key", "")
    )
    tfvars["collective_learning_approval_public_key"] = (
        collective_approval_public_key or previous.get("collective_learning_approval_public_key", "")
    )
    role_values = {
        "hermes_role_blueprint": role_blueprint or previous.get("hermes_role_blueprint", ""),
        "hermes_role_blueprint_source": role_blueprint_source or previous.get("hermes_role_blueprint_source", ""),
        "hermes_role_blueprint_path": role_blueprint_path or previous.get("hermes_role_blueprint_path", ""),
        "hermes_role_source_root": role_source_root or previous.get("hermes_role_source_root", ""),
        "hermes_role_release": role_release or previous.get("hermes_role_release", ""),
        "hermes_role_release_commit": role_release_commit or previous.get("hermes_role_release_commit", ""),
        "worker_assignment_scope": assignment_scope or previous.get("worker_assignment_scope", ""),
    }
    missing = [
        key for key in ("hermes_role_blueprint", "hermes_role_blueprint_source", "hermes_role_release", "hermes_role_release_commit")
        if not role_values[key]
    ]
    if missing:
        raise ValueError(f"Hermes Role Release configuration requires: {', '.join(missing)}.")
    if not re.fullmatch(r"[0-9a-fA-F]{40}", role_values["hermes_role_release_commit"]):
        raise ValueError("hermes_role_release_commit must be a full 40-character Git commit SHA.")
    tfvars.update({key: value for key, value in role_values.items() if value})
    if role_values["hermes_role_blueprint_source"] == "local":
        from scripts.role_bundle import build_role_bundle, resolve_source_root

        resolved_role_root = resolve_source_root(role_values["hermes_role_source_root"])
        if role_values["hermes_role_source_root"]:
            tfvars["hermes_role_source_root"] = str(resolved_role_root)
        _, tfvars["hermes_role_bundle_sha256"] = build_role_bundle({
            "blueprint": role_values["hermes_role_blueprint"], "path": role_values["hermes_role_blueprint_path"],
            "release": role_values["hermes_role_release"], "commit": role_values["hermes_role_release_commit"],
            "source_root": role_values["hermes_role_source_root"],
        }, verify=False)
    else:
        tfvars.pop("hermes_role_bundle_sha256", None)
        tfvars.pop("hermes_role_source_root", None)
    resolved_agent365_client_id = agent365_client_id or previous.get("agent365_client_id", "")
    resolved_agent365_tenant_id = agent365_tenant_id or previous.get("agent365_tenant_id", "")
    if resolved_agent365_client_id:
        tfvars["agent365_client_id"] = resolved_agent365_client_id
    if resolved_agent365_tenant_id:
        tfvars["agent365_tenant_id"] = resolved_agent365_tenant_id
    old_image = previous.get("runtime_image", "")
    old_source = previous.get("runtime_disk_source_image", "")
    if runtime_image and runtime_image != old_image and old_source and not runtime_disk_source_image:
        raise ValueError("A changed runtime_image requires runtime_disk_source_image; refusing a stale disk source.")
    if runtime_disk_source_image and runtime_disk_source_image != old_source and old_image and not runtime_image:
        raise ValueError("A changed runtime_disk_source_image requires runtime_image.")
    if runtime_image or old_image:
        tfvars["runtime_image"] = runtime_image or old_image
    if runtime_disk_source_image or old_source:
        tfvars["runtime_disk_source_image"] = runtime_disk_source_image or old_source
    return tfvars


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare Hermes Worker bootstrap values and write apps generated tfvars.")
    parser.add_argument("--state-name", default="hermes", help="Worker state directory under .local (default: hermes).")
    parser.add_argument("--autopilot-name", default="")
    parser.add_argument(
        "--deployer-principal-id", default="",
        help="Stable original deployment principal object ID; preserved on updates.",
    )
    parser.add_argument(
        "--worker-owner-id", default="",
        help="Entra object ID of the Worker owner (Agent Identity sponsor); only this user receives the learning digest.",
    )
    parser.add_argument(
        "--chat-client-ids", default="",
        help="Comma-separated Entra application IDs of chat front ends that may message the Worker instead of Teams.",
    )
    parser.add_argument(
        "--chat-service-urls", default="",
        help="Comma-separated HTTPS URLs of the chat services that receive the Worker's replies.",
    )
    parser.add_argument(
        "--simulator-channel-client-id", default="",
        help="Application ID of the chat simulator channel app that may message this Agent 365 Worker.",
    )
    parser.add_argument(
        "--simulator-service-url", default="",
        help="HTTPS origin of the chat simulator that receives the Worker's replies.",
    )
    parser.add_argument("--api-server-key", default="", help="Hermes API_SERVER_KEY. Generated when omitted.")
    parser.add_argument("--role-blueprint", default="", help="Hermes Role Blueprint name.")
    parser.add_argument("--role-blueprint-source", default="", help="Git repository URL containing the Role Blueprint.")
    parser.add_argument("--role-blueprint-path", default="", help="Role Blueprint path relative to the source root.")
    parser.add_argument("--role-source-root", default="", help="Optional external local directory containing --role-blueprint-path.")
    parser.add_argument("--role-release", default="", help="Expected distribution.yaml Role Release.")
    parser.add_argument("--role-release-commit", default="", help="Full immutable Git commit SHA for the Role Release.")
    parser.add_argument("--assignment-scope", default="", help="Person, team, or workstream assigned to this Worker.")
    parser.add_argument(
        "--user-scheduling-enabled",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Enable Hermes cron schedules through the per-Worker Service Bus queue.",
    )
    parser.add_argument("--user-scheduling-max-concurrent-calls", type=int, default=None)
    parser.add_argument("--user-scheduling-max-delivery-count", type=int, default=None)
    parser.add_argument("--user-scheduling-lock-renewal-seconds", type=int, default=None)
    parser.add_argument(
        "--servicebus-dream-enabled",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Schedule platform Dreaming through the Worker Service Bus queue.",
    )
    parser.add_argument(
        "--servicebus-dream-cron-expression",
        default="",
    )
    parser.add_argument("--scheduled-learning-focus", default="")
    parser.add_argument("--scheduled-learning-max-records", type=int, default=None)
    parser.add_argument("--scheduled-learning-retry-limit", type=int, default=None)
    parser.add_argument("--scheduled-learning-retry-backoff-seconds", type=int, default=None)
    parser.add_argument("--collective-approval-identity-file", default="", help="Local Ed25519 approval identity file.")
    parser.add_argument("--runtime-image", default="", help="Hermes runtime image digest.")
    parser.add_argument(
        "--runtime-disk-source-image",
        default="",
        help=(
            "Tagged OCI image used only to build the ACA Sandbox disk "
            "image. Runtime deployment remains pinned by --runtime-image."
        ),
    )
    parser.add_argument("--runtime-disk-image-name", default="", help="ACA Sandbox runtime disk image name.")
    parser.add_argument("--agent365-client-id", default="", help="Agent 365 blueprint app ID for Microsoft Agents SDK auth.")
    parser.add_argument("--agent365-tenant-id", default="", help="Tenant ID for Microsoft Agents SDK auth. Defaults to tenant if omitted by Terraform.")
    parser.add_argument(
        "--agent365-from-generated",
        action="store_true",
        help="Load only the existing Agent 365 blueprint ID; workload authentication uses managed identity federation.",
    )
    parser.add_argument("--runtime-only", action="store_true", help="Only write .local/<state-name>/apps tfvars, not terraform/apps active tfvars.")
    args = parser.parse_args()
    runtime = "hermes"
    state_name = args.state_name
    autopilot_name = args.autopilot_name or state_name

    previous = existing_app_tfvars(runtime, state_name)
    deployer_principal_id = resolve_deployer_principal_id(previous, args.deployer_principal_id)
    agent365_auth = load_agent365_auth(runtime, state_name) if args.agent365_from_generated else {}
    collective_identity_path = (
        Path(args.collective_approval_identity_file)
        if args.collective_approval_identity_file
        else runtime_workspace(runtime, state_name) / "collective-learning-approval.json"
    )
    collective_identity = load_or_create_collective_approval_identity(collective_identity_path)

    tfvars = build_tfvars(
        deployer_principal_id=deployer_principal_id,
        worker_owner_id=args.worker_owner_id,
        chat_client_ids=args.chat_client_ids,
        chat_service_urls=args.chat_service_urls,
        simulator_channel_client_id=args.simulator_channel_client_id,
        simulator_service_url=args.simulator_service_url,
        runtime=runtime,
        autopilot_name=autopilot_name,
        previous=previous,
        api_server_key=args.api_server_key,
        runtime_image=args.runtime_image,
        runtime_disk_source_image=args.runtime_disk_source_image,
        runtime_disk_image_name=args.runtime_disk_image_name,
        agent365_client_id=args.agent365_client_id or agent365_auth.get("client_id", ""),
        agent365_tenant_id=args.agent365_tenant_id,
        role_blueprint=args.role_blueprint,
        role_blueprint_source=args.role_blueprint_source,
        role_blueprint_path=args.role_blueprint_path,
        role_source_root=args.role_source_root,
        role_release=args.role_release,
        role_release_commit=args.role_release_commit,
        assignment_scope=args.assignment_scope,
        user_scheduling_enabled=args.user_scheduling_enabled,
        user_scheduling_max_concurrent_calls=args.user_scheduling_max_concurrent_calls,
        user_scheduling_max_delivery_count=args.user_scheduling_max_delivery_count,
        user_scheduling_lock_renewal_seconds=args.user_scheduling_lock_renewal_seconds,
        servicebus_dream_enabled=args.servicebus_dream_enabled,
        servicebus_dream_cron_expression=args.servicebus_dream_cron_expression,
        scheduled_learning_focus=args.scheduled_learning_focus,
        scheduled_learning_max_records=args.scheduled_learning_max_records,
        scheduled_learning_retry_limit=args.scheduled_learning_retry_limit,
        scheduled_learning_retry_backoff_seconds=args.scheduled_learning_retry_backoff_seconds,
        collective_approval_private_key=collective_identity.get("privateKey", ""),
        collective_approval_public_key=collective_identity.get("publicKey", ""),
    )
    runtime_path = runtime_app_tfvars_path(runtime, state_name)
    write_tfvars(runtime_path, tfvars)
    active_path = APPS_DIR / "generated.app.auto.tfvars.json"
    precedence_path = APPS_DIR / "generated.runtime.auto.tfvars.json"
    if not args.runtime_only:
        write_tfvars(active_path, tfvars)
        write_tfvars(precedence_path, tfvars)
    print(
        json.dumps(
            {
                "runtime": runtime,
                "stateName": state_name,
                "workerId": autopilot_name,
                "runtimeTfvarsFile": str(runtime_path),
                "activeTfvarsFile": "" if args.runtime_only else str(active_path),
                "activePrecedenceTfvarsFile": "" if args.runtime_only else str(precedence_path),
                "collectiveApprovalIdentityFile": str(collective_identity_path) if collective_identity_path else "",
                "apiServerKeyConfigured": bool(tfvars.get("api_server_key")),
                "next": "Run terraform apply in terraform/apps. The bridge uses a managed identity for Azure API calls.",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
