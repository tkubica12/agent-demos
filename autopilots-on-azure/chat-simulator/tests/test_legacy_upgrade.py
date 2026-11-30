"""Upgrade over a database written by the pre-thread simulator (commit f38d22c), using the committed SQL dump."""

import base64
import json
import sqlite3
from pathlib import Path

import pytest

from tests.test_agent_channel import AGENT_A, CHANNEL_ID, app, bearer, client  # noqa: F401


LEGACY_SQL = Path(__file__).parent / "fixtures" / "legacy_f38d22c.sql"
FILE_BYTES = {
    "sample.txt": b"sample bytes",
    "chart.png": base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    ),
}


def stored_activities(database):
    connection = sqlite3.connect(database)
    try:
        return {row[0]: json.loads(row[1]) for row in connection.execute("SELECT id, activity FROM messages")}
    finally:
        connection.close()


@pytest.fixture
def settings(settings):
    database = settings.database_url.removeprefix("sqlite:///")
    connection = sqlite3.connect(database)
    try:
        connection.executescript(LEGACY_SQL.read_text(encoding="utf-8"))
        files = connection.execute("SELECT id, name FROM files").fetchall()
    finally:
        connection.close()
    settings.storage_path.mkdir(parents=True)
    for file_id, name in files:
        (settings.storage_path / file_id).write_bytes(FILE_BYTES[name])
    return settings


def test_legacy_data_renders_unchanged_and_gains_group_threads(client, app, settings, accounts, issuer):
    database = settings.database_url.removeprefix("sqlite:///")
    original = stored_activities(database)
    owner, member = accounts["owner"]["headers"], accounts["member"]["headers"]
    agent = bearer(issuer, CHANNEL_ID, AGENT_A)
    chats = {chat["name"]: chat["conversationId"] for chat in client.get("/api/chats", headers=owner).json()}
    group, personal = chats["Legacy group"], chats["Alex Novák, Agent A"]

    messages = client.get(f"/api/conversations/{group}/messages", headers=owner).json()
    question = messages[0]["id"]
    assert [(m["text"], m["replyToId"], m["threadId"]) for m in messages] == [
        ("Legacy group question", None, None), ("Legacy group agent answer", question, None),
        ("Legacy group agent file", question, None), ("Legacy group follow-up", None, None),
    ]
    [image] = messages[2]["attachments"]
    download = client.get(image["downloadUrl"], headers=member)
    assert download.content == FILE_BYTES["chart.png"] and download.headers["content-type"] == "image/png"
    assert [(m["text"], m["threadId"]) for m in client.get(
        f"/api/conversations/{personal}/messages", headers=owner).json()] == [
        ("Legacy personal hello", None), ("Legacy personal agent answer", None),
    ]
    channel = client.get("/api/teams", headers=owner).json()[0]["channels"][0]["conversationId"]
    thread = client.get(f"/api/conversations/{channel}/messages", headers=owner).json()
    assert [(m["text"], m["threadId"]) for m in thread] == [
        ("Hello", None), ("Legacy channel thread reply", thread[0]["id"]),
        ("Legacy agent channel thread reply", thread[0]["id"]),
    ]
    history = client.get(f"/v3/conversations/{group}/messages", headers=agent).json()["value"]
    assert [(m["text"], m["replyCount"], m["from"]["role"]) for m in history] == [
        ("Legacy group question", 0, "user"), ("Legacy group agent answer", 0, "bot"),
        ("Legacy group agent file", 0, "bot"), ("Legacy group follow-up", 0, "user"),
    ]
    assert stored_activities(database) == original

    plain = client.post(f"/v3/conversations/{group}/activities/{question}", headers=agent,
                        json={"type": "message", "text": "Another plain answer"})
    assert client.get(f"/api/messages/{plain.json()['id']}", headers=owner).json()["threadId"] is None
    edited = client.put(f"/v3/conversations/{group}/activities/{messages[1]['id']}", headers=agent,
                        json={"type": "message", "text": "Edited legacy answer"})
    assert edited.status_code == 200
    answer = client.get(f"/api/messages/{messages[1]['id']}", headers=owner).json()
    assert (answer["text"], answer["replyToId"], answer["threadId"]) == ("Edited legacy answer", question, None)

    reply = client.post(f"/api/conversations/{group}/messages", headers=member,
                        json={"text": "Thread on a legacy answer", "replyToId": messages[1]["id"]}).json()
    assert reply["threadId"] == messages[1]["id"]
    delivered = app.state.protocol_fixture["activities"][-1]
    assert delivered["conversation"]["id"] == f"{group};messageid={messages[1]['id']}"
    assert delivered["channelData"]["replyChain"] == {"id": messages[1]["id"]}
    chained = client.post(f"/v3/conversations/{group}/replyChains/{question}", headers=agent,
                          json={"type": "message", "text": "Thread on the legacy question"})
    assert chained.status_code == 200
    replies = client.get(f"/v3/conversations/{group}/messages", headers=agent,
                         params={"replyChainId": question}).json()["value"]
    assert [m["text"] for m in replies] == ["Legacy group question", "Thread on the legacy question"]
    timeline = client.get(f"/v3/conversations/{group}/messages", headers=agent).json()["value"]
    assert [m["replyCount"] for m in timeline] == [1, 1, 0, 0, 0]
