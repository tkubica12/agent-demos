import hashlib
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from microsoft_agents.activity import Activity

from backend.app import create_app
from backend import db


def test_files_identity_sha_headers_attachment_ownership(client, accounts, resources):
    owner = accounts["owner"]["headers"]
    member = accounts["member"]["headers"]
    payload = b"<svg onload='alert(1)'>synthetic bytes</svg>\x00\xff"
    cid = resources["conversation"]
    response = client.post(f"/api/conversations/{cid}/files", headers=owner,
                           files={"file": ("../../danger.svg", payload, "image/svg+xml")})
    assert response.status_code == 201
    file = response.json()
    assert file["name"] == "../../danger.svg"
    assert file["size"] == len(payload)
    assert file["sha256"] == hashlib.sha256(payload).hexdigest()
    response = client.get(file["downloadUrl"], headers=member)
    assert response.status_code == 200
    assert response.content == payload
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["content-type"] == "application/octet-stream"
    assert "filename*=UTF-8''" in response.headers["content-disposition"]
    assert client.get(f"/api/files/{file['id']}", headers=member).json() == file
    assert file in client.get(f"/api/conversations/{cid}/files", headers=member).json()
    assert client.post(f"/api/conversations/{cid}/messages", headers=member, json={
        "text": "Another author's unattached upload", "attachmentIds": [file["id"]],
    }).status_code == 403
    assert client.post(f"/api/conversations/{cid}/messages", headers=owner, json={
        "text": "duplicate", "attachmentIds": [file["id"], file["id"]],
    }).status_code == 422
    other = resources["chat"]["conversationId"]
    assert client.post(f"/api/conversations/{other}/messages", headers=owner, json={
        "text": "cross-conversation upload", "attachmentIds": [file["id"]],
    }).status_code == 403
    response = client.post(f"/api/conversations/{cid}/messages", headers=owner, json={
        "text": "", "attachmentIds": [file["id"]],
    })
    assert response.status_code == 201
    message = response.json()
    assert message["attachments"] == [file]
    assert client.post(f"/api/conversations/{cid}/messages", headers=owner, json={
        "text": "reassignment", "attachmentIds": [file["id"]],
    }).status_code == 409
    activity = next(a for a in client.get("/api/activities/export", headers=owner).json() if a["id"] == message["id"])
    assert Activity.model_validate(activity)
    assert activity["attachments"][0]["content"]["downloadUrl"] == file["downloadUrl"]
    # Personal and group chat uploads use the same authorization/byte-preserving path.
    response = client.post(f"/api/conversations/{other}/files", headers=member,
                           files={"file": ("report.txt", payload, "text/plain")})
    assert response.status_code == 201
    assert client.get(response.json()["downloadUrl"], headers=owner).content == payload
    assert client.get(response.json()["downloadUrl"], headers=accounts["outsider"]["headers"]).status_code == 403


def test_configured_limit_boundary_and_streamed_overflow_cleanup(client, app, settings, accounts, resources):
    owner = accounts["owner"]["headers"]
    cid = resources["conversation"]
    limit = 3 * 1024 * 1024
    with TestClient(create_app(replace(settings, max_file_bytes=limit))) as limited:
        assert limited.get("/api/config").json()["maxFileBytes"] == limit
        # A real multipart request exercises actual streamed bytes, not a forged Content-Length.
        payload = b"x" * limit
        response = limited.post(f"/api/conversations/{cid}/files", headers=owner,
                                files={"file": ("boundary.bin", payload, "application/octet-stream")})
        assert response.status_code == 201
        assert response.json()["size"] == limit
        assert response.json()["sha256"] == hashlib.sha256(payload).hexdigest()
        before = set(app.state.storage.root.iterdir())
        response = limited.post(f"/api/conversations/{cid}/files", headers=owner,
                                files={"file": ("too-large.bin", payload + b"x", "application/octet-stream")})
        assert response.status_code == 413
        assert response.json()["detail"] == "File exceeds the 3 MB (3145728 bytes) limit"
        response = limited.post(f"/api/conversations/{cid}/files", headers=owner,
                                files={"file": ("declared-too-large.bin", payload * 2, "application/octet-stream")})
        assert response.status_code == 413
        assert set(app.state.storage.root.iterdir()) == before
        assert not list(app.state.storage.root.glob("*.partial"))
        assert len(limited.get(f"/api/conversations/{cid}/files", headers=owner).json()) == 2


def test_default_limit_is_250_mib_and_configurable_from_environment(settings, monkeypatch):
    from backend.config import Settings

    assert settings.max_file_bytes == 250 * 1024 * 1024
    monkeypatch.setenv("TSIM_MAX_FILE_BYTES", "1048576")
    assert Settings.from_env().max_file_bytes == 1048576
    for invalid in ("lots", "0"):
        monkeypatch.setenv("TSIM_MAX_FILE_BYTES", invalid)
        with pytest.raises(ValueError, match="TSIM_MAX_FILE_BYTES"):
            Settings.from_env()


def test_moved_file_storage_writes_new_files_and_keeps_legacy_files_readable(
    client, app, settings, accounts, resources, tmp_path, monkeypatch,
):
    from backend.config import Settings

    owner = accounts["owner"]["headers"]
    legacy, cid = resources["file"], resources["conversation"]
    assert app.state.storage.roots == (settings.storage_path.resolve(),)
    moved = (tmp_path / "blob" / "files").resolve()
    monkeypatch.setenv("TSIM_FILE_STORAGE_PATH", str(moved))
    assert Settings.from_env().files_root == moved
    with TestClient(create_app(replace(settings, file_storage_path=moved))) as relocated:
        storage = relocated.app.state.storage
        assert relocated.get(legacy["downloadUrl"], headers=owner).content == b"sample bytes"
        response = relocated.post(f"/api/conversations/{cid}/files", headers=owner,
                                  files={"file": ("new.txt", b"new bytes", "text/plain")})
        assert response.status_code == 201
        created = response.json()["id"]
        assert (moved / created).is_file() and not (settings.storage_path / created).exists()
        assert (settings.storage_path / legacy["id"]).is_file() and not (moved / legacy["id"]).exists()
        assert relocated.get(response.json()["downloadUrl"], headers=owner).content == b"new bytes"
        assert not list(moved.glob("*.partial")) and not list(settings.storage_path.glob("*.partial"))
        for root, file_id in ((moved, legacy["id"]), (settings.storage_path, created)):
            (root / f"{file_id}.partial").write_bytes(b"interrupted")
        storage.discard(legacy["id"])
        storage.discard(created)
        assert not storage.exists(legacy["id"]) and not storage.exists(created)
        assert not list(moved.iterdir()) and not list(settings.storage_path.glob(f"{created}*"))
        assert not list(settings.storage_path.glob(f"{legacy['id']}*"))


def test_streaming_tiny_chunks_no_length_and_malformed_multipart(client, app, accounts, resources):
    owner = accounts["owner"]["headers"]
    cid = resources["conversation"]
    boundary = "test-boundary"
    payload = b"abc" * 1024
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"chunks.bin\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n").encode() + payload + f"\r\n--{boundary}--\r\n".encode()

    def chunks():
        for start in range(0, len(body), 19):
            yield body[start:start + 19]

    response = client.post(f"/api/conversations/{cid}/files",
                           headers={**owner, "Content-Type": f"multipart/form-data; boundary={boundary}"},
                           content=chunks())
    assert response.status_code == 201
    assert response.json()["sha256"] == hashlib.sha256(payload).hexdigest()
    before = set(app.state.storage.root.iterdir())
    for malformed in (b"not multipart", body[:-24]):
        response = client.post(f"/api/conversations/{cid}/files",
                               headers={**owner, "Content-Type": f"multipart/form-data; boundary={boundary}"},
                               content=malformed)
        assert response.status_code == 422
        assert set(app.state.storage.root.iterdir()) == before
    response = client.post(f"/api/conversations/{cid}/files", headers=owner, files=[
        ("file", ("one.txt", b"one", "text/plain")),
        ("file", ("two.txt", b"two", "text/plain")),
    ])
    assert response.status_code == 422
    assert set(app.state.storage.root.iterdir()) == before


def test_disk_failure_keeps_database_and_storage_consistent(client, app, accounts, resources, monkeypatch):
    before = set(app.state.storage.root.iterdir())
    def fail(_):
        raise OSError("Synthetic disk failure")
    monkeypatch.setattr(app.state.storage, "complete", fail)
    # TestClient normally propagates server exceptions; the transaction must still be rolled back.
    import pytest
    with pytest.raises(OSError, match="Synthetic disk failure"):
        client.post(f"/api/conversations/{resources['conversation']}/files", headers=accounts["owner"]["headers"],
                    files={"file": ("failed.txt", b"cannot persist", "text/plain")})
    assert set(app.state.storage.root.iterdir()) == before
    assert len(client.get(f"/api/conversations/{resources['conversation']}/files",
                          headers=accounts["owner"]["headers"]).json()) == 1
