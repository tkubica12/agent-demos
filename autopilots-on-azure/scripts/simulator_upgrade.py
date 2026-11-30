"""In-place simulator updates: the Sandbox, its URL, Data Disk and settings stay; only application code changes.

Sandbox IDs (and therefore URLs) are server-assigned, so replacing the Sandbox would change the URL. A changed image
is instead exported from a short-lived Sandbox created from the new disk image, installed as a release directory on
the simulator Data Disk and activated through the existing service settings file (UVICORN_APP_DIR). Activation is
preceded by a preflight of the new release against a copy of the live database and followed by a health check with
automatic restoration of the previous settings.
"""
from __future__ import annotations

import base64
import hashlib
import json
import shlex
import time
from typing import Any

from azure.containerapps.sandbox import AddVolumeMountRequest

from scripts.sandbox_services import require_exec_success, require_service_health


CONFIG_PATH = "/tmp/simulator-service.json"
PYTHON = "/app/.venv/bin/python"
APPLICATION = "/app"
RELEASES = "/mnt/tsim/releases"
ARCHIVE = "/tmp/tsim-release.tar.gz"
FILES_VOLUME = "simulator-files"
FILES_MOUNT = "/mnt/tsim-files"
FILE_STORAGE_PATH = FILES_MOUNT + "/files"
RELEASE_SERVICE = "simulator-release"
RELEASE_KEYS = frozenset({"TSIM_RELEASE", "UVICORN_APP_DIR", "TSIM_FILE_STORAGE_PATH"})
PREFLIGHT_PORT = 8765

EXPORT_SCRIPT = r'''
import base64, glob, gzip, hashlib, io, json, os, sys, tarfile
params = json.loads(base64.b64decode(sys.argv[1]))
application = params["application"]
entries = []
for top in ("backend", "frontend/dist"):
    for directory, subdirectories, names in os.walk(os.path.join(application, top)):
        for name in subdirectories:
            if os.path.islink(os.path.join(directory, name)):
                raise SystemExit("Release export refuses symbolic links: " + os.path.join(directory, name))
        subdirectories[:] = sorted(name for name in subdirectories if name != "__pycache__")
        for name in sorted(names):
            path = os.path.join(directory, name)
            if os.path.islink(path) or not os.path.isfile(path):
                raise SystemExit("Release export refuses non-regular files: " + path)
            if not name.endswith(".pyc"):
                entries.append(os.path.relpath(path, application).replace(os.sep, "/"))
files = {}
for relative in entries:
    with open(os.path.join(application, relative), "rb") as handle:
        files[relative] = hashlib.sha256(handle.read()).hexdigest()
manifest = {
    "schema": 1, "release": params["release"], "image": params["image"],
    "python": "%d.%d" % sys.version_info[:2],
    "distributions": sorted(os.path.basename(path) for path in glob.glob(
        os.path.join(application, ".venv", "lib", "python*", "site-packages", "*.dist-info"))),
    "files": files,
}

def add(tar, name, data):
    info = tarfile.TarInfo(name)
    info.size, info.mode, info.mtime, info.uid, info.gid = len(data), 0o644, 0, 0, 0
    tar.addfile(info, io.BytesIO(data))

with open(params["archive"], "wb") as raw:
    with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as tar:
            add(tar, "release.json", json.dumps(manifest, sort_keys=True).encode())
            for relative in entries:
                with open(os.path.join(application, relative), "rb") as handle:
                    add(tar, relative, handle.read())
with open(params["archive"], "rb") as handle:
    digest = hashlib.sha256(handle.read()).hexdigest()
print(json.dumps({"sha256": digest, "files": len(entries), "distributions": len(manifest["distributions"])}))
'''

INSTALL_SCRIPT = r'''
import base64, glob, hashlib, json, os, re, shutil, sys, tarfile
params = json.loads(base64.b64decode(sys.argv[1]))
application, releases, release, archive = params["application"], params["releases"], params["release"], params["archive"]
target = os.path.join(releases, release)

def digest(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()

def installed(directory):
    found = {}
    for root, _, names in os.walk(directory):
        for name in names:
            relative = os.path.relpath(os.path.join(root, name), directory).replace(os.sep, "/")
            if relative != "release.json":
                found[relative] = digest(os.path.join(root, name))
    return found

try:
    if digest(archive) != params["sha256"]:
        raise SystemExit("The transferred release archive does not match the exported archive.")
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        for member in members:
            parts = member.name.split("/")
            if (not member.isfile() or member.name.startswith("/") or ".." in parts or "" in parts
                    or not (member.name == "release.json" or member.name.startswith(("backend/", "frontend/dist/")))):
                raise SystemExit("The release archive contains an unexpected entry: " + member.name)
        manifest = json.load(tar.extractfile("release.json"))
        if manifest.get("schema") != 1 or manifest.get("release") != release:
            raise SystemExit("The release archive does not describe release " + release + ".")
        if {member.name for member in members} != {"release.json", *manifest["files"]}:
            raise SystemExit("The release archive does not match its manifest.")
        python = "%d.%d" % sys.version_info[:2]
        distributions = sorted(os.path.basename(path) for path in glob.glob(
            os.path.join(application, ".venv", "lib", "python*", "site-packages", "*.dist-info")))
        if manifest["python"] != python or manifest["distributions"] != distributions:
            raise SystemExit(
                "The new simulator image changes Python " + manifest["python"] + " vs " + python
                + " or its dependencies (added " + json.dumps(sorted(set(manifest["distributions"]) - set(distributions)))
                + ", removed " + json.dumps(sorted(set(distributions) - set(manifest["distributions"])))
                + "). An in-place update cannot apply it; the running simulator was not changed."
            )
        os.makedirs(releases, exist_ok=True)
        os.chown(releases, 0, 0)
        os.chmod(releases, 0o755)
        if os.path.isdir(target) and installed(target) == manifest["files"]:
            status = "reused"
        else:
            partial = target + ".partial"
            shutil.rmtree(partial, ignore_errors=True)
            for member in members:
                destination = os.path.join(partial, *member.name.split("/"))
                os.makedirs(os.path.dirname(destination), exist_ok=True)
                with tar.extractfile(member) as source, open(destination, "wb") as handle:
                    shutil.copyfileobj(source, handle)
            if installed(partial) != manifest["files"]:
                raise SystemExit("The extracted release does not match its manifest.")
            for root, directories, names in os.walk(partial):
                os.chown(root, 0, 0)
                os.chmod(root, 0o755)
                for name in names:
                    os.chown(os.path.join(root, name), 0, 0)
                    os.chmod(os.path.join(root, name), 0o644)
            if os.path.exists(target):
                shutil.rmtree(target + ".stale", ignore_errors=True)
                os.rename(target, target + ".stale")
            os.rename(partial, target)
            status = "installed"
    keep = {release, params["keep"]}
    for name in os.listdir(releases):
        if re.fullmatch(r"[0-9a-f]{32}(\.partial|\.stale)?", name) and name not in keep:
            shutil.rmtree(os.path.join(releases, name))
    print(json.dumps({"status": status, "release": release, "files": len(manifest["files"])}))
finally:
    if os.path.exists(archive):
        os.remove(archive)
'''

MOUNT_PROBE = r'''
import os, sys, uuid
mount, directory = sys.argv[1], sys.argv[2]
os.setgroups([])
os.setgid(10001)
os.setuid(10001)
if not os.path.ismount(mount):
    raise SystemExit(mount + " is not mounted yet.")
os.makedirs(directory, exist_ok=True)
probe = os.path.join(directory, ".probe-" + uuid.uuid4().hex)
with open(probe, "wb") as handle:
    handle.write(b"ok")
os.rename(probe, probe + ".renamed")
os.remove(probe + ".renamed")
print("writable")
'''

CONFIG_READ = (
    "import json, os; path = " + repr(CONFIG_PATH) + "; "
    "print(json.dumps(json.load(open(path))['environment'] if os.path.exists(path) else None))"
)

PREFLIGHT_SCRIPT = r'''
import base64, json, os, pathlib, shutil, sqlite3, subprocess, sys, time, urllib.request
params = json.loads(base64.b64decode(sys.argv[1]))
environment, release, port = params["environment"], params["release"], params["port"]
base = None
for pid in filter(str.isdigit, os.listdir("/proc")):
    try:
        with open("/proc/" + pid + "/cmdline", "rb") as handle:
            command = handle.read().split(b"\0")
        if b"backend.container_start" in command:
            with open("/proc/" + pid + "/environ", "rb") as handle:
                base = dict(item.decode().split("=", 1) for item in handle.read().split(b"\0") if b"=" in item)
            break
    except OSError:
        continue
if base is None:
    raise SystemExit("The simulator supervisor is not running; inspect the Sandbox before updating it.")
os.setgroups([])
os.setgid(10001)
os.setuid(10001)
root = pathlib.Path("/tmp/tsim-preflight")
shutil.rmtree(root, ignore_errors=True)
root.mkdir(mode=0o700)
url = environment.get("TSIM_DATABASE_URL", "")
if not url.startswith("sqlite:////"):
    raise SystemExit("Preflight requires the simulator SQLite database on an absolute path.")
copy = root / "simulator.db"

def counts(path):
    with sqlite3.connect(path) as database:
        tables = [name for (name,) in database.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return {name: database.execute('SELECT COUNT(*) FROM "' + name.replace('"', '""') + '"').fetchone()[0]
                for name in tables}

before = {}
live = url[len("sqlite:///"):]
if os.path.exists(live):
    source, target = sqlite3.connect(live), sqlite3.connect(copy)
    source.backup(target)
    source.close()
    target.close()
    before = counts(copy)
log_path = root / "service.log"
process = subprocess.Popen(
    [sys.executable, "-m", "uvicorn", "backend.app:create_app", "--factory",
     "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
    cwd="/app", stdin=subprocess.DEVNULL, stdout=open(log_path, "wb"), stderr=subprocess.STDOUT,
    env={**base, **environment, "TSIM_DATABASE_URL": "sqlite:///" + str(copy),
         "TSIM_STORAGE_PATH": str(root / "files"), "TSIM_FILE_STORAGE_PATH": str(root / "new-files")},
)

def fail(message):
    raise SystemExit(message + "\n" + log_path.read_text(errors="replace")[-4000:])

try:
    deadline = time.monotonic() + 120
    health = None
    while health is None:
        if process.poll() is not None:
            fail("The new simulator release exited during preflight.")
        if time.monotonic() > deadline:
            fail("The new simulator release did not become healthy during preflight.")
        try:
            with urllib.request.urlopen("http://127.0.0.1:" + str(port) + "/api/health", timeout=5) as response:
                health = json.load(response)
        except OSError:
            time.sleep(1)
    if health.get("release") != release:
        fail("Preflight reached release " + repr(health.get("release")) + " instead of " + release + ".")
    with urllib.request.urlopen("http://127.0.0.1:" + str(port) + "/", timeout=10) as response:
        if response.status != 200 or b"<html" not in response.read(4096).lower():
            fail("The new simulator release did not serve its web application.")
    after = counts(copy)
    lost = {name: [count, after.get(name)] for name, count in before.items()
            if after.get(name) is None or after[name] < count}
    if lost:
        fail("The new simulator release removed data from the preflight database copy: " + json.dumps(lost))
    print(json.dumps({"release": release, "tables": len(after), "rows": sum(before.values())}))
finally:
    process.terminate()
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
    shutil.rmtree(root, ignore_errors=True)
'''


def encoded(payload: dict) -> str:
    return base64.b64encode(json.dumps(payload).encode()).decode()


def run_script(sandbox: Any, script: str, operation: str, *arguments: str) -> str:
    result = sandbox.exec(" ".join([PYTHON, "-c", shlex.quote(script), *map(shlex.quote, arguments)]))
    require_exec_success(result, operation)
    return result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""


def release_environment(binding: dict) -> dict[str, str]:
    """Service settings that select the installed simulator release and its file storage."""
    if not binding.get("release"):
        return {}
    environment = {"TSIM_RELEASE": binding["release"], "TSIM_FILE_STORAGE_PATH": binding["file_storage_path"]}
    if binding.get("application_directory"):
        environment["UVICORN_APP_DIR"] = binding["application_directory"]
    return environment


def read_config(sandbox: Any) -> dict[str, str] | None:
    return json.loads(run_script(sandbox, CONFIG_READ, "Reading simulator settings"))


def write_config(sandbox: Any, environment: dict[str, str]) -> None:
    sandbox.write_file(CONFIG_PATH + ".next", json.dumps({"environment": environment}), mode="0600")
    require_exec_success(sandbox.exec(
        "chown 10001:10001 " + shlex.quote(CONFIG_PATH + ".next")
        + " && chmod 0600 " + shlex.quote(CONFIG_PATH + ".next")
        + " && mv " + shlex.quote(CONFIG_PATH + ".next") + " " + shlex.quote(CONFIG_PATH)),
                         "Activating simulator settings")


def export_release(group: Any, binding: dict, labels: dict, disk: str, image: str, release: str) -> tuple[bytes, str]:
    """Copy the application files out of the new image with a short-lived Sandbox that has no ports or volumes."""
    body = {
        "sourcesRef": {"diskImage": {"id": disk}},
        "resources": {"cpu": "1000m", "memory": "2048Mi", "disk": "10Gi"},
        "lifecycle": {
            "autoSuspendPolicy": {"enabled": False, "mode": "Disk"},
            "autoDeletePolicy": {"enabled": False},
        },
        "labels": {**labels, "service": RELEASE_SERVICE, "image": release},
        "entrypoint": [PYTHON, "-c", "import time; time.sleep(86400)"],
        "cmd": [],
        "skipEgressProxy": False,
    }
    if binding.get("vnet_connection_name"):
        body["customerVnetConnectionName"] = binding["vnet_connection_name"]
    created = group._dp_put(group._group_path + "/sandboxes", body)
    source = group.get_sandbox_client(created["id"])
    try:
        source.ensure_running(timeout=600)
        summary = json.loads(run_script(source, EXPORT_SCRIPT, "Exporting the simulator release", encoded({
            "application": APPLICATION, "archive": ARCHIVE, "release": release, "image": image,
        })))
        archive = source.read_file(ARCHIVE)
        if hashlib.sha256(archive).hexdigest() != summary["sha256"]:
            raise RuntimeError("The downloaded simulator release archive is incomplete.")
        return archive, summary["sha256"]
    finally:
        source.begin_delete(polling_timeout=600).result()


def install_release(sandbox: Any, archive: bytes, digest: str, release: str, keep: str) -> dict:
    sandbox.write_file(ARCHIVE, archive, mode="0600")
    return json.loads(run_script(sandbox, INSTALL_SCRIPT, "Installing the simulator release", encoded({
        "application": APPLICATION, "releases": RELEASES, "release": release, "archive": ARCHIVE,
        "sha256": digest, "keep": keep,
    })))


def ensure_file_volume(group: Any, sandbox: Any, sandbox_id: str, labels: dict) -> None:
    """Mount the AzureBlob file volume (added live to existing Sandboxes) and prove the service user can write it."""
    volumes = {volume.name: volume for volume in group.list_volumes()}
    if FILES_VOLUME not in volumes:
        group.create_volume(FILES_VOLUME, type="AzureBlob", labels=labels)
    elif volumes[FILES_VOLUME].type != "AzureBlob" or any(
        volumes[FILES_VOLUME].labels.get(key) != value for key, value in labels.items()
    ):
        raise ValueError("The simulator file volume has unexpected ownership or type.")
    mounts = {
        item.get("volumeName"): item.get("mountpoint")
        for item in group._dp_get(group._group_path + "/sandboxes/" + sandbox_id).get("volumes") or []
    }
    if FILES_VOLUME not in mounts:
        sandbox.add_volume_mount(AddVolumeMountRequest(FILES_VOLUME, FILES_MOUNT))
    elif mounts[FILES_VOLUME] != FILES_MOUNT:
        raise ValueError(f"The simulator file volume is mounted at {mounts[FILES_VOLUME]}, not {FILES_MOUNT}.")
    deadline = time.monotonic() + 180
    detail = ""
    while time.monotonic() < deadline:
        result = sandbox.exec(" ".join([PYTHON, "-c", shlex.quote(MOUNT_PROBE), FILES_MOUNT, FILE_STORAGE_PATH]))
        if type(result.exit_code) is int and result.exit_code == 0:
            return
        detail = result.stderr
        time.sleep(3)
    raise TimeoutError(f"The simulator file volume did not become writable: {detail}")


def preflight(sandbox: Any, environment: dict[str, str], release: str) -> dict:
    """Start the new release beside the live service against a copy of the live database."""
    return json.loads(run_script(sandbox, PREFLIGHT_SCRIPT, "Simulator release preflight", encoded({
        "environment": environment, "release": release, "port": PREFLIGHT_PORT,
    })))


def restart(sandbox: Any) -> None:
    sandbox.begin_stop(polling_timeout=900).result()
    sandbox.begin_resume(polling_timeout=900).result()
    sandbox.ensure_running(timeout=900)


def activate(sandbox: Any, previous: dict[str, str], desired: dict[str, str], release: str) -> None:
    write_config(sandbox, desired)
    try:
        require_service_health(sandbox, 8000, release, health_path="/api/health")
    except Exception:
        restore(sandbox, previous)
        raise


def restore(sandbox: Any, previous: dict[str, str]) -> None:
    """Return to the previous settings and reboot, because a failed release may have stopped the supervisor."""
    try:
        write_config(sandbox, previous)
    except Exception:
        restart(sandbox)
        write_config(sandbox, previous)
    restart(sandbox)
    require_service_health(sandbox, 8000, previous.get("TSIM_RELEASE", ""), health_path="/api/health")


def apply_release(
    group: Any, sandbox: Any, sandbox_id: str, *, binding: dict, labels: dict, disk: str, image: str,
    release: dict,
) -> None:
    """Install, verify and activate a release in the existing simulator Sandbox without changing its identity."""
    previous = read_config(sandbox)
    if release["application_directory"]:
        active = (previous or {}).get("UVICORN_APP_DIR", "")
        archive, digest = export_release(group, binding, labels, disk, image, release["release"])
        install_release(sandbox, archive, digest, release["release"],
                        active.rsplit("/", 1)[-1] if active.startswith(RELEASES + "/") else "")
    ensure_file_volume(group, sandbox, sandbox_id, labels)
    if previous is None:
        return
    desired = {**{key: value for key, value in previous.items() if key not in RELEASE_KEYS},
               **release_environment(release)}
    if desired == previous:
        return
    preflight(sandbox, desired, release["release"])
    activate(sandbox, previous, desired, release["release"])
