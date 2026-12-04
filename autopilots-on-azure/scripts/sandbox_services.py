from __future__ import annotations

import hashlib
import json
import re
import shlex
import time
import uuid
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urlsplit

from azure.containerapps.sandbox import SandboxGroupClient, endpoint_for_region
from azure.containerapps.sandbox import SandboxVolume
from azure.core.exceptions import AzureError, ResourceNotFoundError
from azure.core.rest import HttpRequest
from azure.identity import AzureCliCredential

from scripts.sandbox_runtime import (
    config_from_environment,
    deploy_agent_sandbox,
    existing_named,
    require_runtime_ready,
    runtime_config_revision,
    run_text,
)
from scripts.application_releases import (
    PYTHON_BASE_IMAGE, ApplicationRelease, build_release, install_release,
)
from bridge.transport_ingress import CALLBACK_PORT
from scripts.prebuilt_images import IMAGE_PATTERN


DISK_IMAGE_AUDIENCE = "https://management.azuredevcompute.io/.default"

SERVICE_CONFIG_PATH = "/app/.sandbox-service.json"
BOOTSTRAP = """
import json, os, pathlib, subprocess, time
path = pathlib.Path("/app/.sandbox-service.json")
deadline = time.monotonic() + 900
while not path.exists():
    if time.monotonic() > deadline:
        raise RuntimeError("Sandbox deployment did not supply service configuration")
    time.sleep(1)
with open("/app/.sandbox-service.log", "a") as log:
    previous = ""
    process = None
    while True:
        content = path.read_text()
        if content != previous:
            config = json.loads(content)
            if process is not None:
                process.terminate()
                try:
                    process.wait(timeout=45)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=15)
            environment = dict(os.environ)
            environment.update(config["environment"])
            process = subprocess.Popen(
                config["command"], cwd=config["workingDirectory"],
                env=environment, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            )
            previous = content
        if process.poll() is not None:
            raise RuntimeError("Application process exited: " + str(process.returncode))
        time.sleep(1)
""".strip()


@dataclass(frozen=True)
class SandboxService:
    role: str
    image: str
    port: int
    command: tuple[str, ...]
    environment: dict[str, str]
    auto_suspend: bool = True
    disk_source_image: str = ""
    release: ApplicationRelease | None = None
    source_commit: str = ""


def disk_image_request(source: str, name: str, identity_client_id: str, vnet_connection_name: str = "") -> dict:
    """Native-v2 registry conversion authenticated by the Sandbox Group's managed identity."""
    body = {
        "source": {"kind": "registry", "imageUrl": source},
        "labels": {"name": name},
    }
    if identity_client_id:
        body["source"]["managedIdentityClientId"] = identity_client_id
    if vnet_connection_name:
        body["customerVnetConnectionName"] = vnet_connection_name
    return body


def convert_disk_image(client: Any, body: dict, *, timeout_seconds: int = 900, poll_seconds: int = 5) -> str:
    submitted = client._send_request(HttpRequest(
        "PUT", f"{client._endpoint}{client._group_path}/diskimages/v2/async", json=body,
    )).json()
    operation_id = str(submitted.get("operationId") or "")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", operation_id):
        raise RuntimeError("Disk image conversion did not return an operation ID.")
    deadline = time.monotonic() + timeout_seconds
    while True:
        result = client._send_request(HttpRequest(
            "GET", f"{client._endpoint}{client._group_path}/diskimages/operations/{operation_id}",
        )).json()
        status = result.get("status")
        if status == "Succeeded":
            disk_id = str((result.get("diskImage") or {}).get("id") or "")
            if not disk_id:
                raise RuntimeError(f"Disk image conversion {operation_id} succeeded without a disk image ID.")
            return disk_id
        if status == "Failed":
            raise RuntimeError(
                f"Disk image conversion {operation_id} failed: {result.get('errorMessage') or 'no detail'}. "
                "Inspect this exact operation before retrying; registry access and VNet egress must permit its source."
            )
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Disk image conversion {operation_id} is still {status}; inspect it before retrying.")
        time.sleep(poll_seconds)


def prepare_disk_image(client: Any, *, role: str, image: str, source: str, acr_name: str,
                       subscription_id: str, identity_client_id: str, vnet_connection_name: str = "") -> str:
    name = f"{role}-{hashlib.sha256(image.encode()).hexdigest()[:20]}"
    disk = existing_named(client.list_disk_images(), name)
    if image.startswith("ghcr.io/"):
        if not re.fullmatch(IMAGE_PATTERN, image) or source != image:
            raise ValueError(f"{role} requires the exact immutable public GHCR source, without a mutable conversion tag.")
        if disk is None:
            disk = client.get_disk_image(convert_disk_image(
                client, disk_image_request(image, name, "", vnet_connection_name),
            ))
        if (disk.status.state not in {"Ready", "Succeeded"}
                or not disk.image or disk.image.base != image):
            raise RuntimeError(f"{role} converted disk must be Ready and retain the exact pinned GHCR digest.")
        return disk.id
    if disk is None:
        if image == PYTHON_BASE_IMAGE and role != "runtime":
            disk = client.begin_create_disk_image(
                image, name=name, polling_timeout=900,
            ).result()
            if not disk.image or disk.image.base != image:
                raise RuntimeError(f"{role} disk conversion did not retain the pinned Python source.")
            if disk.status.state not in {"Ready", "Succeeded"}:
                raise RuntimeError(f"{role} disk image is not ready: {disk.status.state}")
            return disk.id
        registry = f"{acr_name}.azurecr.io/"
        if not image.startswith(registry) or "@sha256:" not in image or not source.startswith(registry):
            raise ValueError(f"{role} requires an ACR digest and a conversion source in the same registry.")
        repository, expected_digest = image[len(registry):].split("@", 1)
        source_repository = source[len(registry):]
        if source_repository.split(":", 1)[0] != repository:
            raise ValueError(f"{role} conversion source must use the deployed image repository.")
        actual_digest = run_text([
            "az", "acr", "repository", "show", "--name", acr_name, "--subscription", subscription_id,
            "--image", source_repository, "--query", "digest", "--output", "tsv", "--only-show-errors",
        ])
        if actual_digest != expected_digest:
            raise ValueError(f"{role} conversion source does not match the deployed image digest.")
        disk = client.get_disk_image(convert_disk_image(
            client, disk_image_request(source, name, identity_client_id, vnet_connection_name),
        ))
    if disk.status.state not in {"Ready", "Succeeded"}:
        raise RuntimeError(f"{role} disk image {disk.id} is not ready: {disk.status.state}")
    return disk.id


def text(value: Any) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


def require_private_endpoint(origin: str, binding: dict) -> None:
    if not binding.get("private_network_enabled"):
        return
    domain = binding.get("private_domain", "").lower().rstrip(".")
    parsed = urlsplit(origin)
    if (binding.get("public_network_access") != "Disabled" or not binding.get("vnet_connection_name")
            or not domain or parsed.scheme != "https" or not parsed.hostname
            or not parsed.hostname.lower().endswith("." + domain)
            or parsed.username or parsed.password or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment):
        raise RuntimeError("Private ingress must use the linked Express environment HTTPS domain; public fallback is forbidden.")


def worker_settings(config: dict, platform: dict, infrastructure: dict, endpoints: dict) -> dict[str, str]:
    """All Worker deployment settings; the gateway receives only its own subset."""
    groups = infrastructure["sandbox_groups"]
    runtime = groups["runtime"]
    gateway = groups["gateway"]
    tenant = config["agent365_tenant_id"] or infrastructure["tenant_id"]
    environment = {
        key.upper(): text(value)
        for key, value in config.items()
        if key.startswith(("hermes_role_", "scheduled_learning_", "servicebus_dream_", "collective_learning_"))
    }
    environment.update({
        "AUTOPILOT_NAME": config["autopilot_name"],
        "WORKER_ID": config["autopilot_name"],
        "WORKER_ASSIGNMENT_SCOPE": config["worker_assignment_scope"],
        "AZURE_TENANT_ID": tenant,
        "AZURE_SUBSCRIPTION_ID": infrastructure["subscription_id"],
        "AZURE_RESOURCE_GROUP": infrastructure["resource_group_name"],
        "AZURE_REGION": infrastructure["sandbox_location"],
        "AZURE_CLIENT_ID": gateway["identity_client_id"],
        "AZURE_SANDBOX_GROUP": runtime["name"],
        "SANDBOX_VNET_CONNECTION_NAME": runtime["vnet_connection_name"],
        "AGENT_RUNTIME_MANAGED_IDENTITY_CLIENT_ID": runtime["identity_client_id"],
        "AGENT_RUNTIME_IMAGE": config["runtime_image"],
        "AGENT_RUNTIME_DISK_IMAGE_ID": endpoints["runtime_disk_image_id"],
        "AGENT_RUNTIME_DISK_IMAGE_NAME": config["runtime_disk_image_name"],
        "API_SERVER_KEY": config["api_server_key"],
        "PREVIOUS_API_SERVER_KEY": config["previous_api_server_key"],
        "HERMES_BRIDGE_TIMEOUT_SECONDS": "900",
        "FOUNDRY_OPENAI_BASE_URL": platform["foundry_openai_base_url"],
        "APPLICATIONINSIGHTS_CONNECTION_STRING": platform["application_insights_connection_string"],
        "FOUNDRY_PROJECT_ENDPOINT": platform["foundry_project_endpoint"],
        "FOUNDRY_AGENT_NAME": infrastructure["foundry_agent_name"],
        "OTEL_AGENT_ID": infrastructure["foundry_agent_name"],
        "OTEL_TRACES_SAMPLER_ARG": "1.0",
        "OTEL_SERVICE_VERSION": PYTHON_BASE_IMAGE.split("@")[-1],
        "OTEL_CONTAINER_IMAGE": PYTHON_BASE_IMAGE,
        "HERMES_MODEL": platform["model_deployment_name"],
        "GENERATED_APPS_SANDBOX_GROUP": groups["generated-apps"]["name"],
        "GENERATED_APPS_REGION": infrastructure["sandbox_location"],
        "GENERATED_APPS_VNET_CONNECTION_NAME": groups["generated-apps"].get("vnet_connection_name", ""),
        "PRIVATE_NETWORK_ENABLED": text(config.get("private_network_enabled", False)),
        "PRIVATE_INCIDENTS_MCP_URL": endpoints.get("private_mcp_url", ""),
        "PRIVATE_INCIDENTS_MCP_SCOPE": config["private_mcp_api_audience"] + "/.default",
        "PUBLIC_SHIPMENTS_MCP_UPSTREAM_URL": endpoints.get("public_shipments_mcp_url", ""),
        "PUBLIC_SHIPMENTS_MCP_SCOPE": config["public_shipments_mcp_api_audience"] + "/.default",
        "ROLE_MCP_UPSTREAMS_JSON": role_mcp_upstreams(config, endpoints),
        "AGENT365_TENANT_ID": tenant,
        "AGENT365_BLUEPRINT_CLIENT_ID": config["agent365_client_id"],
        "AGENT365_AGENT_IDENTITY_CLIENT_ID": config["agent365_agent_identity_client_id"],
        "AGENT365_AGENT_USER_ID": config["agent365_agent_user_id"],
        "AGENT365_AGENT_USER_PRINCIPAL_NAME": config["agent365_agent_user_principal_name"],
        "WORKER_OWNER_ID": config["worker_owner_id"],
        "COLLECTIVE_LEARNING_OPERATOR_CLIENT_ID": config.get("collective_learning_operator_client_id", ""),
        "CHAT_CLIENT_IDS": config.get("chat_client_ids", ""),
        "CHAT_SERVICE_URLS": config.get("chat_service_urls", ""),
        "SIMULATOR_CHANNEL_CLIENT_ID": config.get("simulator_channel_client_id", ""),
        "SIMULATOR_SERVICE_URL": config.get("simulator_url", ""),
        **(
            {"ATTACHMENT_DOWNLOAD_ORIGINS": text(config["simulator_url"]).rstrip("/")}
            if config.get("simulator_url")
            else {}
        ),
        "USE_AGENTIC_AUTH": "true",
        "CONNECTIONS__SERVICE_CONNECTION__SETTINGS__CLIENTID": config["agent365_client_id"],
        "CONNECTIONS__SERVICE_CONNECTION__SETTINGS__TENANTID": tenant,
        "CONNECTIONS__SERVICE_CONNECTION__SETTINGS__AUTHTYPE": "FederatedCredentials",
        "CONNECTIONS__SERVICE_CONNECTION__SETTINGS__FEDERATEDCLIENTID": gateway["identity_client_id"],
        "USER_SCHEDULING_ENABLED": text(config["user_scheduling_enabled"]),
        "DOCUMENT_RETRY_ENABLED": text(config["document_retry_enabled"]),
        "SERVICEBUS_DREAM_ENABLED": text(config["servicebus_dream_enabled"]),
        "SERVICEBUS_DREAM_CRON_EXPRESSION": config["servicebus_dream_cron_expression"],
        "SCHEDULER_SERVICEBUS_NAMESPACE": platform["scheduler_servicebus_fully_qualified_namespace"],
        "SCHEDULER_SERVICEBUS_QUEUE": infrastructure["scheduler_servicebus_queue_name"],
        "SCHEDULER_MAX_LOCK_RENEWAL_SECONDS": text(config["user_scheduling_lock_renewal_seconds"]),
        "SCHEDULER_MAX_DELIVERY_COUNT": text(config["user_scheduling_max_delivery_count"]),
    })
    for name, value in config.items():
        if name.startswith(("workiq_", "powerbi_", "scheduled_learning_")):
            key = name.upper().replace("_MCP_URL", "_MCP_UPSTREAM_URL")
            environment[key] = text(value)
    transport = infrastructure.get("transport")
    simulator = config.get("channel", "agent365") == "simulator"
    native_transport = config.get("native_transport_enabled", True)
    if not isinstance(transport, dict) and not simulator and native_transport:
        raise ValueError("Apply the Worker's native transport infrastructure before deploying applications.")
    if not native_transport:
        environment["NATIVE_TRANSPORT_ENABLED"] = "false"
    environment.update({
        "TRANSPORT_ROLE": "gateway",
        "TRANSPORT_JOURNAL_PATH": "/data/autopilots/transport.db",
        "TRANSPORT_JOURNAL_BACKUP": "/backup/transport/journal.db",
    })
    if isinstance(transport, dict):
        environment.update({
            "TRANSPORT_CALLBACK_PRINCIPAL_ID": transport["connector_principal_id"],
            "TRANSPORT_CALLBACK_TENANT_ID": infrastructure["tenant_id"],
            "TRANSPORT_CONNECTION_ID": transport["connection_ids"]["gateway"],
            "SCHEDULER_SERVICEBUS_NAMESPACE": transport["namespace"],
        })
    if simulator:
        from scripts.simulator_channel import simulator_worker_environment

        environment = simulator_worker_environment(config, infrastructure, environment)
    if config.get("generated_chat_files_enabled"):
        environment["GENERATED_CHAT_FILES_ENABLED"] = "true"
    return environment


RUNTIME_ONLY_SETTINGS = frozenset({
    "AZURE_SANDBOX_GROUP",
    "AZURE_REGION",
    "SANDBOX_VNET_CONNECTION_NAME",
    "AGENT_RUNTIME_MANAGED_IDENTITY_CLIENT_ID",
    "AGENT_RUNTIME_IMAGE",
    "AGENT_RUNTIME_DISK_IMAGE_ID",
    "AGENT_RUNTIME_DISK_IMAGE_NAME",
    "PREVIOUS_API_SERVER_KEY",
    "FOUNDRY_OPENAI_BASE_URL",
    "PRIVATE_INCIDENTS_MCP_URL",
    "PRIVATE_INCIDENTS_MCP_SCOPE",
    "PUBLIC_SHIPMENTS_MCP_UPSTREAM_URL",
    "PUBLIC_SHIPMENTS_MCP_SCOPE",
    "ROLE_MCP_UPSTREAMS_JSON",
    "HERMES_ROLE_SOURCE_ROOT",
    "WORKER_ASSIGNMENT_SCOPE",
})


def gateway_environment(settings: dict[str, str]) -> dict[str, str]:
    """Messaging settings only: the gateway reaches runtime compute through AGENT_RUNTIME_URL."""
    return {
        key: value
        for key, value in settings.items()
        if key not in RUNTIME_ONLY_SETTINGS and not key.startswith(("WORKIQ_", "POWERBI_"))
    }


def deploy_runtime(settings: dict[str, str], gateway_url: str, credential: Any, *, source_commit: str = "") -> dict[str, Any]:
    """Create or reuse runtime compute at deployment and return its native OnDemand endpoint."""
    config = config_from_environment({**settings, "AUTOPILOT_BRIDGE_URL": gateway_url})
    if settings.get("GENERATED_CHAT_FILES_ENABLED") == "true":
        config = replace(config, environment={**config.environment, "GENERATED_CHAT_FILES_ENABLED": "true"})
        config = replace(config, runtime_config_revision=runtime_config_revision(config))
    if settings.get("USE_AGENTIC_AUTH", "true") == "false":
        environment = {
            key: value for key, value in config.environment.items()
            if not key.startswith(("AGENT365_", "WORKIQ_", "POWERBI_", "SIMULATOR_"))
        }
        environment.update({key: settings[key] for key in (
            "WORKER_OWNER_ID", "USE_AGENTIC_AUTH",
        )})
        environment.update({key: settings[key] for key in (
            "PRIVATE_NETWORK_ENABLED", "GENERATED_APPS_VNET_CONNECTION_NAME",
        ) if key in settings})
        if settings.get("HERMES_ROLE_BUNDLE_SHA256"):
            environment["HERMES_ROLE_BUNDLE_SHA256"] = settings["HERMES_ROLE_BUNDLE_SHA256"]
        config = replace(config, environment=environment)
        config = replace(config, runtime_config_revision=runtime_config_revision(config))
    config = replace(
        config,
        command=("/app/.venv/bin/python", "/app/container_start.py", "runtime") if source_commit else ("python3", "-c", BOOTSTRAP),
        args=(), always_on=bool(source_commit), persistent_home=bool(source_commit),
    )
    if source_commit:
        config = replace(config, environment={
            **config.environment, "AUTOPILOTS_SERVICE_CONFIG": SERVICE_CONFIG_PATH,
            "RUNTIME_BACKUP_DIR": "/data",
        })
        config = replace(config, runtime_config_revision=runtime_config_revision(config))
    runtime = deploy_agent_sandbox(config, credential=credential)
    role_bundle = {
        "source": settings.get("HERMES_ROLE_BLUEPRINT_SOURCE", ""),
        "blueprint": settings.get("HERMES_ROLE_BLUEPRINT", ""),
        "path": settings.get("HERMES_ROLE_BLUEPRINT_PATH", ""),
        "source_root": settings.get("HERMES_ROLE_SOURCE_ROOT", ""),
        "release": settings.get("HERMES_ROLE_RELEASE", ""),
        "commit": settings.get("HERMES_ROLE_RELEASE_COMMIT", ""),
        "bundle_sha256": settings.get("HERMES_ROLE_BUNDLE_SHA256", ""),
    }
    release = None if source_commit else build_release("runtime", base_image=config.runtime_image_reference, role_bundle=role_bundle)
    release_id = source_commit or release.digest
    with SandboxGroupClient(
        endpoint_for_region(config.region), credential,
        subscription_id=config.subscription_id, resource_group=config.resource_group,
        sandbox_group=config.sandbox_group, audience=DISK_IMAGE_AUDIENCE, read_timeout=1800,
    ) as group:
        sandbox = group.get_sandbox_client(runtime.sandbox_id)
        sandbox.ensure_running(timeout=600)
        directory = "/app" if source_commit else install_release(sandbox, release)
        environment = dict(config.environment)
        if settings.get("HERMES_ROLE_BUNDLE_SHA256"):
            environment["HERMES_ROLE_BUNDLE_SHA256"] = settings["HERMES_ROLE_BUNDLE_SHA256"]
        environment.update({
            "APPLICATION_RELEASE": release_id,
            "OTEL_SERVICE_VERSION": release_id,
            "AUTOPILOTS_APPLICATION_ROOT": directory,
            "PYTHONPATH": directory,
            "AUTOPILOTS_PLUGIN_PATH": directory + ":/opt/autopilots/hermes-site",
            "HERMES_BUNDLED_SKILLS": directory + "/runtime_skills",
        })
        if source_commit and role_bundle["source"] == "local":
            from scripts.role_bundle import publish_role_bundle

            environment["HERMES_ROLE_BUNDLE_ROOT"] = publish_role_bundle(sandbox, role_bundle)
        deployed = {
            "environment": environment,
            "command": ["/app/.venv/bin/python", directory + "/start_hermes.py"],
            "workingDirectory": directory, "release": release_id,
        }
        if runtime.reused_existing_sandbox:
            previous = json.loads(sandbox.read_file(SERVICE_CONFIG_PATH))
            if previous != deployed:
                with service_maintenance(sandbox):
                    require_quiescent_service(sandbox, previous, config.port)
                    try:
                        write_service_settings(sandbox, deployed)
                        require_service_health(sandbox, config.port, release_id)
                    except (AzureError, OSError, ValueError, RuntimeError) as error:
                        try:
                            write_service_settings(sandbox, previous)
                            require_service_health(sandbox, config.port, previous["release"])
                        except (AzureError, OSError, ValueError, RuntimeError) as rollback:
                            error.add_note(f"Restoring previous runtime application failed: {rollback}")
                        raise
        else:
            write_service_settings(sandbox, deployed)
        require_service_health(sandbox, config.port, release_id)
        if source_commit:
            require_always_running(group, runtime.sandbox_id)
    if source_commit:
        print(f"Runtime {runtime.sandbox_id}: authenticated management loopback health passed.", flush=True)
    else:
        seconds = require_runtime_ready(runtime.endpoint_url)
        print(
            f"Runtime {runtime.sandbox_id} healthy through OnDemand ingress after {seconds:.1f}s "
            f"({'reused' if runtime.reused_existing_sandbox else 'created'}).",
            flush=True,
        )
    return {
        "runtime_url": runtime.endpoint_url, "runtime_sandbox_id": runtime.sandbox_id,
        "runtime_application_release": release_id,
    }


def mcp_service(role: str, config: dict, infrastructure: dict) -> SandboxService:
    private = role == "private-mcp"
    audience = config["private_mcp_api_audience" if private else "public_shipments_mcp_api_audience"]
    if not audience:
        raise ValueError(f"{role} requires its existing Entra API audience.")
    tenant = infrastructure["tenant_id"]
    environment = {
        "HOST": "0.0.0.0",
        "PORT": "8765",
        "MCP_AUTH_MODE": "entra_agent_identity" if private else "entra",
        "MCP_JWKS_URL": f"https://login.microsoftonline.com/{tenant}/discovery/v2.0/keys",
        "MCP_JWT_ISSUER": f"https://login.microsoftonline.com/{tenant}/v2.0",
        "MCP_JWT_AUDIENCE": audience.removeprefix("api://"),
    }
    if private:
        environment.update({
            "MCP_REQUIRED_ROLES": "Incidents.Read.All",
            "MCP_ALLOWED_CLIENT_IDS": config["agent365_agent_identity_client_id"],
            "MCP_ALLOWED_OBJECT_IDS": config["agent365_agent_identity_object_id"],
        })
    else:
        environment.update({"MCP_ALLOWED_SCOPES": "Shipments.Read", "MCP_ALLOWED_ROLES": "Shipments.Read.All"})
    return SandboxService(
        role=role,
        image=PYTHON_BASE_IMAGE,
        disk_source_image=PYTHON_BASE_IMAGE,
        port=8765,
        command=("/app/.venv/bin/python", "-m", "private_incidents_mcp.server" if private else "public_shipments_mcp.server"),
        environment=environment,
        release=build_release(role),
    )


RESERVED_SERVICE_NAMES = frozenset({
    "runtime", "gateway", "private-mcp", "public-mcp", "generated-apps",
    "private-incidents", "public-shipments", "m365-collaboration", "simulator-chat",
})


def role_mcp_servers(config: dict) -> dict[str, dict]:
    """Role-owned MCP servers of this Worker, keyed by the server name Hermes sees."""
    servers = config.get("role_mcp_servers") or {}
    for name, spec in servers.items():
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", name) or name in RESERVED_SERVICE_NAMES or name.startswith("workiq-"):
            raise ValueError(f"Role MCP server name {name!r} is invalid or reserved.")
        if missing := [key for key in ("source_directory", "package", "api_audience", "required_role") if not spec.get(key)]:
            raise ValueError(f"Role MCP server {name!r} requires: {', '.join(missing)}.")
    return servers


def role_mcp_endpoint_prefix(name: str) -> str:
    return "role_mcp_" + name.replace("-", "_")


def role_mcp_upstreams(config: dict, endpoints: dict) -> str:
    servers = {
        name: {
            "upstreamUrl": endpoints[role_mcp_endpoint_prefix(name) + "_url"],
            "scope": spec["api_audience"] + "/.default",
            "agentUserTokenHeaders": spec.get("agent_user_token_headers") or {},
        }
        for name, spec in role_mcp_servers(config).items()
    }
    return json.dumps(servers, sort_keys=True, separators=(",", ":")) if servers else ""


def role_mcp_service(name: str, spec: dict, config: dict, infrastructure: dict) -> SandboxService:
    """One role-owned MCP server that admits only this Worker's Agent Identity."""
    tenant = infrastructure["tenant_id"]
    base_image = config.get("bridge_image") or PYTHON_BASE_IMAGE
    disk_source = config.get("bridge_disk_source_image") or base_image
    return SandboxService(
        role=name,
        image=base_image,
        disk_source_image=disk_source,
        port=8765,
        command=("/app/.venv/bin/python", "-m", spec["package"] + ".server"),
        environment={
            **(spec.get("environment") or {}),
            "HOST": "0.0.0.0",
            "PORT": "8765",
            "MCP_AUTH_MODE": "entra_agent_identity",
            "MCP_JWKS_URL": f"https://login.microsoftonline.com/{tenant}/discovery/v2.0/keys",
            "MCP_JWT_ISSUER": f"https://login.microsoftonline.com/{tenant}/v2.0",
            "MCP_JWT_AUDIENCE": spec["api_audience"].removeprefix("api://"),
            "MCP_REQUIRED_ROLES": spec["required_role"],
            "MCP_ALLOWED_CLIENT_IDS": config["agent365_agent_identity_client_id"],
            "MCP_ALLOWED_OBJECT_IDS": config["agent365_agent_identity_object_id"],
        },
        release=build_release(name, base_image=base_image, source=spec),
    )


def service_body(service: SandboxService, group: dict, disk_id: str, worker: str) -> dict:
    body = {
        "sourcesRef": {"diskImage": {"id": disk_id}},
        "resources": {"cpu": "500m", "memory": "1024Mi", "disk": "10Gi"},
        "lifecycle": {"autoSuspendPolicy": {
            "enabled": service.auto_suspend, "interval": 300,
            "mode": "Memory",
        }},
        "labels": {"app": "autopilots-on-azure", "worker": worker, "service": service.role,
                   "image": hashlib.sha256(service.image.encode()).hexdigest()[:32]},
        "environment": {"SSL_CERT_FILE": "/etc/ssl/certs/ca-certificates.crt",
                        "REQUESTS_CA_BUNDLE": "/etc/ssl/certs/ca-certificates.crt",
                        "AZURE_CLIENT_ID": group["identity_client_id"]},
        "ports": [{"port": service.port, "protocol": "Http", "activationMode": "OnDemand",
                   "auth": {"anonymous": True}}],
        "entrypoint": ["python3", "-c", BOOTSTRAP],
        "cmd": [],
        "skipEgressProxy": False,
    }
    if service.role == "gateway":
        body["resources"]["cpu"] = "750m"
        body["volumes"] = [SandboxVolume("gateway-state", "/backup")._to_dict()]
    if service.source_commit:
        body["entrypoint"] = ["/app/.venv/bin/python", "/app/container_start.py", service.role]
        body["environment"]["AUTOPILOTS_SERVICE_CONFIG"] = SERVICE_CONFIG_PATH
        body["lifecycle"]["autoSuspendPolicy"]["enabled"] = False
        body["lifecycle"]["autoDeletePolicy"] = {"enabled": False}
    if group["vnet_connection_name"]:
        body["customerVnetConnectionName"] = group["vnet_connection_name"]
    body["labels"]["deployment"] = hashlib.sha256(
        json.dumps(body, sort_keys=True).encode()
    ).hexdigest()[:32]
    return body


def require_always_running(group: Any, sandbox_id: str) -> dict:
    model = group._dp_get(group._group_path + "/sandboxes/" + sandbox_id)
    lifecycle = model.get("lifecycle") or {}
    if any((lifecycle.get(name) or {}).get("enabled") is not False
           for name in ("autoSuspendPolicy", "autoDeletePolicy")):
        raise RuntimeError("Sandbox must report BOTH automatic suspend and automatic delete explicitly disabled.")
    if model.get("state") != "Running":
        raise RuntimeError("Always-running Sandbox did not report Running.")
    return {"state": "Running", "auto_suspend": False, "auto_delete": False}


def require_exec_success(result: Any, operation: str) -> None:
    if type(result.exit_code) is not int or result.exit_code != 0:
        raise RuntimeError(f"{operation} failed: {result.stderr}")


def delete_owned_sandboxes(
    groups: list[dict], labels: dict[str, str], *, subscription_id: str, resource_group: str, location: str,
) -> None:
    with AzureCliCredential(subscription=subscription_id, process_timeout=150) as credential, ExitStack() as stack:
        pending = []
        for group in groups:
            expected = (
                f"/subscriptions/{subscription_id}/resourceGroups/{resource_group}"
                f"/providers/Microsoft.App/sandboxGroups/{group['name']}"
            )
            if group["id"].lower() != expected.lower():
                raise ValueError("Sandbox teardown group is outside the captured resource group.")
            client = stack.enter_context(SandboxGroupClient(
                endpoint_for_region(location), credential, subscription_id=subscription_id,
                resource_group=resource_group, sandbox_group=group["name"], audience=DISK_IMAGE_AUDIENCE,
            ))
            try:
                sandboxes = list(client._dp_get(client._group_path + "/sandboxes"))
            except ResourceNotFoundError:
                print(f"Sandbox Group {group['name']} is already absent.")
                continue
            if any(any(item.get("labels", {}).get(key) != value for key, value in labels.items())
                   for item in sandboxes):
                raise ValueError("Sandbox teardown found an instance outside the captured ownership.")
            pending.append((client, sandboxes))
        for client, sandboxes in pending:
            for item in sandboxes:
                client.get_sandbox_client(item["id"]).begin_delete(polling_timeout=600).result()
            if list(client._dp_get(client._group_path + "/sandboxes")):
                raise RuntimeError("Sandbox instances remain; Terraform teardown is refused.")


def configure_callback_port(sandbox: Any, environment: dict[str, str]) -> str:
    principal = environment.get("TRANSPORT_CALLBACK_PRINCIPAL_ID", "")
    tenant = environment.get("TRANSPORT_CALLBACK_TENANT_ID", "")
    if not principal or not tenant:
        raise ValueError("Native scheduling ingress requires the namespace principal and tenant.")
    desired = {
        "port": CALLBACK_PORT, "protocol": "Http", "activationMode": "OnDemand",
        "auth": {"anonymous": False, "entraId": {
            "enabled": True, "tenantIds": [tenant], "objectIds": [principal],
        }},
    }

    def matches(port: dict) -> bool:
        auth = port.get("auth") or {}
        entra = auth.get("entraId") or {}
        return (
            port.get("protocol") == "Http" and port.get("activationMode") == "OnDemand"
            and port.get("url") == desired["url"]
            and auth.get("anonymous") is False and entra.get("enabled") is True
            and entra.get("tenantIds") == [tenant] and entra.get("objectIds") == [principal]
            and not entra.get("emails")
        )

    current = sandbox._dp_get(sandbox._sbx_path)
    ports = current.get("ports", [])
    if {port["port"] for port in ports} - {8000, CALLBACK_PORT}:
        raise ValueError("The gateway has unexpected ports; refusing to replace its ingress policy.")
    public = next((port for port in ports if port["port"] == 8000), None)
    if public is None:
        raise ValueError("The gateway public Teams port is missing.")
    public_url = urlsplit(public.get("url", ""))
    prefix = f"{sandbox.sandbox_id}--8000."
    if (
        public_url.scheme != "https" or not public_url.hostname or not public_url.hostname.startswith(prefix)
        or public_url.path not in ("", "/") or public_url.query or public_url.fragment
        or public_url.port is not None or public_url.username is not None
    ):
        raise ValueError("The existing gateway URL does not match the native Sandbox port URL contract.")
    desired["url"] = f"https://{sandbox.sandbox_id}--{CALLBACK_PORT}.{public_url.hostname[len(prefix):]}"
    native = next((port for port in ports if port["port"] == CALLBACK_PORT), {})
    if not matches(native):
        sandbox._dp_put(sandbox._sbx_path + "/ports", {"ports": [public, desired]})
        current = sandbox._dp_get(sandbox._sbx_path)
        native = next((port for port in current.get("ports", []) if port["port"] == CALLBACK_PORT), {})
    if not matches(native):
        raise RuntimeError("The native callback port did not retain its namespace MI access policy.")
    url = native.get("url", "")
    if urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        raise RuntimeError("The native callback port did not return an HTTPS endpoint.")
    return url.rstrip("/")


def require_service_health(client: Any, port: int, release: str = "", *, health_path: str = "/health") -> None:
    nonce = uuid.uuid4().hex
    probe = (
        "import urllib.request; "
        f"r=urllib.request.urlopen('http://127.0.0.1:{port}{health_path}', timeout=5); "
        "assert r.status == 200; "
        "import json; data=json.load(r); "
        f"assert not {release!r} or data.get('release') == {release!r}; "
        f"print({nonce!r})"
    )
    deadline = time.monotonic() + 180
    detail = ""
    while time.monotonic() < deadline:
        result = client.exec("python3 -c " + shlex.quote(probe))
        if type(result.exit_code) is int and result.exit_code == 0 and result.stdout.strip() == nonce:
            return
        detail = result.stderr
        time.sleep(3)
    raise TimeoutError(f"Sandbox service on port {port} did not become healthy: {detail}")


def write_service_settings(sandbox: Any, settings: dict) -> None:
    sandbox.write_file(SERVICE_CONFIG_PATH + ".next", json.dumps(settings, sort_keys=True), mode="0600")
    require_exec_success(
        sandbox.exec(f"chmod 0600 {SERVICE_CONFIG_PATH}.next && mv {SERVICE_CONFIG_PATH}.next {SERVICE_CONFIG_PATH}"),
        "Activating service configuration",
    )


def require_quiescent_service(sandbox: Any, previous: dict, port: int) -> None:
    if not isinstance(previous, dict):
        raise RuntimeError("The previous application configuration is missing; inspect the owned Sandbox.")
    environment = previous.get("environment", {})
    gateway = environment.get("TRANSPORT_ROLE") == "gateway"
    if (gateway and not environment.get("TRANSPORT_CONNECTION_ID") and environment.get("USE_AGENTIC_AUTH") != "false"
            and environment.get("NATIVE_TRANSPORT_ENABLED") != "false"):
        raise RuntimeError("The previous gateway has no durable scheduling configuration.")
    probe = """
import json,urllib.request
config=json.load(open('/app/.sandbox-service.json'))
environment=config['environment']
gateway=environment.get('TRANSPORT_ROLE')=='gateway'
path='/internal/transport/status' if gateway else '/internal/runtime/status'
request=urllib.request.Request(
 'http://127.0.0.1:__PORT__'+path,
 headers={'X-Autopilot-Key':config['environment']['API_SERVER_KEY']})
with urllib.request.urlopen(request,timeout=30) as response:
 result=json.load(response)
if result['active']:
 raise RuntimeError('Application update refused while durable work is unfinished')
if gateway:
 result['retainedReceiptsAwaitingSettlement']=result['unsettled']
print(json.dumps(result))
""".replace("__PORT__", str(port)).strip()
    result = sandbox.exec("python3 -c " + shlex.quote(probe))
    require_exec_success(result, "Checking application quiescence")


@contextmanager
def service_maintenance(sandbox: Any, *, retire_on_success: bool = False):
    owner = uuid.uuid4().hex
    acquire = (
        "import pathlib; "
        "path=pathlib.Path('/app/.application-maintenance'); "
        f"handle=path.open('x'); handle.write({owner!r}); handle.close()"
    )
    require_exec_success(sandbox.exec("python3 -c " + shlex.quote(acquire)), "Entering application maintenance")
    retired = False
    try:
        yield
        retired = retire_on_success
    finally:
        if not retired:
            release = (
                "import pathlib; path=pathlib.Path('/app/.application-maintenance'); "
                f"assert path.read_text()=={owner!r}, 'Maintenance belongs to another operation'; path.unlink()"
            )
            require_exec_success(
                sandbox.exec("python3 -c " + shlex.quote(release)), "Leaving application maintenance",
            )


def deploy_service(
    client: Any,
    service: SandboxService,
    group: dict,
    worker: str,
    *,
    disk_image_id: str,
    endpoint_environment: Any = None,
) -> dict:
    """Deploy one service; endpoint_environment derives settings that need this service's native URL."""
    if not disk_image_id:
        raise ValueError("A deployment-prepared disk image ID is required.")
    if service.release is None and not service.source_commit:
        raise ValueError(f"{service.role} requires a verified application release.")
    release_id = service.source_commit or service.release.digest
    if service.role == "gateway":
        volumes = {volume.name: volume for volume in client.list_volumes()}
        if "gateway-state" not in volumes:
            client.create_volume(
                "gateway-state", type="DataDisk" if service.source_commit else "AzureBlob",
                **({"size": "5Gi"} if service.source_commit else {}),
                labels={"app": "autopilots-on-azure", "worker": worker},
            )
        elif volumes["gateway-state"].type != ("DataDisk" if service.source_commit else "AzureBlob"):
            raise ValueError("The gateway-state volume is not the expected persistent volume type.")
        elif service.source_commit and any(
            volumes["gateway-state"].labels.get(key) != value
            for key, value in {"app": "autopilots-on-azure", "worker": worker}.items()
        ):
            raise ValueError("The gateway Data Disk has unexpected ownership.")
    image_hash = hashlib.sha256(service.image.encode()).hexdigest()[:32]
    body = service_body(service, group, disk_image_id, worker)
    existing = [
        item for item in client._dp_get(f"{client._group_path}/sandboxes")
        if item.get("labels", {}).get("worker") == worker
        and item.get("labels", {}).get("service") == service.role
    ]
    matching = [
        item for item in existing
        if item.get("labels", {}).get("image") == image_hash
        and item.get("labels", {}).get("deployment") == body["labels"]["deployment"]
        and client.get_sandbox_client(item["id"]).get().state != "Failed"
    ]
    if len(matching) > 1:
        raise RuntimeError(f"Multiple current {service.role} Sandboxes exist; refusing ambiguous deployment.")
    old_clients = []
    superseded_ids = []
    sandbox = None
    created = not matching
    previous = None
    config_changed = False
    callback_url = ""
    maintenance = ExitStack()
    try:
        if matching:
            sandbox = client.get_sandbox_client(matching[0]["id"])
        for item in existing:
            if matching and item["id"] == matching[0]["id"]:
                continue
            old = client.get_sandbox_client(item["id"])
            state = old.get().state
            if state not in {"Running", "Stopped", "Suspended", "Failed"}:
                raise RuntimeError(f"Previous {service.role} Sandbox is still transitioning: {state}")
            was_running = state == "Running"
            if service.source_commit:
                if was_running:
                    previous_settings = json.loads(old.read_file(SERVICE_CONFIG_PATH))
                    with service_maintenance(old, retire_on_success=True):
                        require_quiescent_service(old, previous_settings, service.port)
                    old.begin_stop(polling_timeout=300).result()
                old.begin_delete(polling_timeout=600).result()
                superseded_ids.append(item["id"])
                continue
            old_clients.append((old, was_running))
            superseded_ids.append(item["id"])
            if was_running:
                old.begin_stop(polling_timeout=300).result()
        if created:
            if service.source_commit and service.role == "gateway":
                for _ in range(90):
                    if not client.get_volume("gateway-state").is_attached:
                        break
                    time.sleep(2)
                else:
                    raise TimeoutError("Gateway Data Disk did not detach.")
            result = client._dp_put(
                f"{client._group_path}/sandboxes", body
            )
            sandbox = client.get_sandbox_client(result["id"])
        sandbox.ensure_running(timeout=600)
        current = sandbox.get()
        endpoint = next((p.url for p in current.ports if p.port == service.port), None)
        if not endpoint or urlsplit(endpoint).scheme != "https":
            raise RuntimeError(f"{service.role} has no native HTTPS port URL.")
        require_private_endpoint(endpoint, group)
        environment = dict(service.environment)
        if service.role == "gateway":
            environment["AUTOPILOT_BRIDGE_URL"] = endpoint.rstrip("/")
            environment["TRANSPORT_SELF_URL"] = endpoint.rstrip("/")
            if not created:
                try:
                    previous = json.loads(sandbox.read_file(SERVICE_CONFIG_PATH))
                except ResourceNotFoundError:
                    pass
                maintenance.enter_context(service_maintenance(sandbox))
                require_quiescent_service(sandbox, previous, service.port)
            if environment.get("TRANSPORT_CONNECTION_ID"):
                callback_url = configure_callback_port(sandbox, environment)
        if endpoint_environment is not None:
            environment.update(endpoint_environment(endpoint.rstrip("/")))
        directory = "/app" if service.source_commit else install_release(sandbox, service.release)
        environment["APPLICATION_RELEASE"] = release_id
        environment["OTEL_SERVICE_VERSION"] = release_id
        command = list(service.command)
        command[0] = directory + "/.venv/bin/python"
        settings = {
            "environment": environment, "command": command,
            "workingDirectory": directory, "release": release_id,
        }
        if not created:
            try:
                previous = json.loads(sandbox.read_file(SERVICE_CONFIG_PATH))
            except ResourceNotFoundError:
                pass
        if previous != settings:
            write_service_settings(sandbox, settings)
            config_changed = True
        require_service_health(sandbox, service.port, release_id)
        if service.source_commit:
            require_always_running(client, sandbox.sandbox_id)
    except (AzureError, OSError, ValueError, RuntimeError) as exc:
        try:
            if created and sandbox is not None:
                sandbox.begin_delete(polling_timeout=600).result()
            elif config_changed and previous is not None:
                write_service_settings(sandbox, previous)
        except (AzureError, OSError, ValueError, RuntimeError) as cleanup_error:
            exc.add_note(f"Sandbox rollback failed: {cleanup_error}")
        for old, was_running in old_clients:
            if not was_running:
                continue
            try:
                old.ensure_running(timeout=600)
            except (AzureError, OSError, RuntimeError) as restart_error:
                exc.add_note(f"Restarting previous Sandbox failed: {restart_error}")
        raise
    finally:
        maintenance.close()
    return {"sandbox_id": sandbox.sandbox_id, "url": endpoint.rstrip("/"),
            **({"callback_url": callback_url} if service.role == "gateway" else {}),
            "image": service.image, "disk_image_id": disk_image_id,
            "application_release": release_id,
            "superseded_sandbox_ids": superseded_ids}


def deploy_sandbox_services(infrastructure: dict, platform: dict) -> dict:
    config = infrastructure["deployment_config"]
    simulator = config.get("channel", "agent365") == "simulator"
    source_commit = config.get("prebuilt_source_commit", "")
    private = config.get("private_network_enabled", False)
    if private and any(
        group.get("public_network_access") != "Disabled" or not group.get("vnet_connection_name")
        for group in infrastructure["sandbox_groups"].values()
    ):
        raise ValueError("Every private Sandbox Group requires disabled public ingress and a native VNet connection.")
    bridge_image = config.get("bridge_image") or PYTHON_BASE_IMAGE
    bridge_source = config.get("bridge_disk_source_image") or PYTHON_BASE_IMAGE
    if private and not source_commit and not bridge_image.startswith(platform["acr_login_server"] + "/"):
        raise ValueError("The private gateway base image must be mirrored into its stack's private ACR.")
    demo_mcp = config.get("demo_mcp_enabled", not simulator)
    role_servers = role_mcp_servers(config)
    if role_servers and source_commit:
        raise ValueError("Role MCP servers require source-release deployment, not prebuilt container images.")
    required_identity = ("agent365_client_id", "agent365_agent_identity_client_id",
                         "agent365_agent_identity_object_id", "agent365_agent_user_id")
    if not simulator and any(not config.get(key) for key in required_identity):
        raise ValueError("Public gateway deployment requires the existing Agent 365 blueprint, Agent Identity and Agent User.")
    if (demo_mcp or role_servers) and infrastructure.get("private_ingress", {}).get("publicNetworkAccess") != "Disabled":
        raise RuntimeError("Private MCP Sandbox Group does not report disabled public ingress.")
    groups = infrastructure["sandbox_groups"]
    roles = tuple(groups)
    if len({groups[role]["name"] for role in roles}) != len(roles):
        raise ValueError("Runtime, gateway and tool roles require separate Sandbox Groups.")
    if len({groups[role]["identity_client_id"] for role in roles}) != len(roles):
        raise ValueError("Sandbox role groups must not share workload identities.")
    for name in ("runtime_image", "runtime_disk_source_image"):
        if not config.get(name):
            raise ValueError(f"{name} is required before Sandbox deployment.")
    endpoints: dict[str, Any] = {}
    services = {}
    with AzureCliCredential(
        subscription=infrastructure["subscription_id"], process_timeout=150,
    ) as credential:
        disks = {}
        for role, prefix in (("runtime", "runtime"), ("private-mcp", "private_mcp"),
                             ("public-mcp", "public_shipments_mcp"), ("gateway", "bridge")):
            if role not in groups:
                continue
            with SandboxGroupClient(
                endpoint_for_region(infrastructure["sandbox_location"]), credential,
                subscription_id=infrastructure["subscription_id"],
                resource_group=infrastructure["resource_group_name"], sandbox_group=groups[role]["name"],
                audience=DISK_IMAGE_AUDIENCE,
            ) as client:
                disks[role] = prepare_disk_image(
                    client, role=role,
                    image=config["runtime_image"] if role == "runtime" else bridge_image,
                    source=config["runtime_disk_source_image"] if role == "runtime" else bridge_source,
                    acr_name=platform["acr_name"], subscription_id=infrastructure["subscription_id"],
                    identity_client_id=groups[role]["identity_client_id"],
                    vnet_connection_name=groups[role].get("vnet_connection_name", "") if private else "",
                )
        endpoints["runtime_disk_image_id"] = disks["runtime"]
        runtime: dict[str, Any] = {}
        if role_servers and "private-mcp" not in groups:
            raise ValueError("Role MCP servers require the private-mcp Sandbox Group; apply Terraform apps first.")
        service_roles = (
            *(("private-mcp",) if demo_mcp else ()),
            *role_servers,
            *(("public-mcp",) if demo_mcp else ()),
            "gateway",
        )
        for role in service_roles:
            host = "private-mcp" if role in role_servers else role
            if host not in groups:
                continue
            group = infrastructure["sandbox_groups"][host]
            endpoint_environment = None
            if role == "gateway":
                settings = worker_settings(config, platform, infrastructure, endpoints)
                service = SandboxService(
                    role="gateway", image=bridge_image, port=8000,
                    disk_source_image=bridge_source,
                    command=("/app/.venv/bin/python", "-m", "bridge.server"),
                    environment=gateway_environment(settings),
                    auto_suspend=not bool(source_commit),
                    release=None if source_commit else build_release("gateway", base_image=bridge_image),
                    source_commit=source_commit,
                )

                def endpoint_environment(gateway_url: str) -> dict[str, str]:
                    runtime.update(deploy_runtime(settings, gateway_url, credential, source_commit=source_commit))
                    return {"AGENT_RUNTIME_URL": runtime["runtime_url"]}
            elif role in role_servers:
                service = role_mcp_service(role, role_servers[role], config, infrastructure)
            else:
                service = mcp_service(role, config, infrastructure)
            with SandboxGroupClient(
                endpoint_for_region(infrastructure["sandbox_location"]), credential,
                subscription_id=infrastructure["subscription_id"],
                resource_group=infrastructure["resource_group_name"], sandbox_group=group["name"],
                audience=DISK_IMAGE_AUDIENCE, read_timeout=1800,
            ) as client:
                result = deploy_service(
                    client, service, group, infrastructure["worker_id"], disk_image_id=disks[host],
                    endpoint_environment=endpoint_environment,
                )
                services[role] = result
                prefix = role_mcp_endpoint_prefix(role) if role in role_servers else {
                    "private-mcp": "private_mcp", "public-mcp": "public_shipments_mcp", "gateway": "bridge",
                }[role]
                endpoints[prefix + "_url"] = result["url"] + ("/mcp" if role != "gateway" else "")
                endpoints[prefix + "_fqdn"] = urlsplit(result["url"]).hostname
                endpoints[prefix + "_sandbox_id"] = result["sandbox_id"]
    return {**endpoints, **runtime, "sandbox_services": services}
